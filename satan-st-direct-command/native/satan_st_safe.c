#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <stddef.h>
#include <time.h>
#include <unistd.h>

#ifndef O_NOFOLLOW
#error "O_NOFOLLOW is required"
#endif
#ifndef O_DIRECTORY
#error "O_DIRECTORY is required"
#endif

#define TARGET "/storage/emulated/0"
#define STORAGE_NAME "storage"
#define LINK_NAME "shared"
#define MAX_LINK_TARGET 256

static void report_errno(const char *what) {
    fprintf(stderr, "satan-st-safe: %s: %s\n", what, strerror(errno));
}

/* Open every component without following symlinks; HOME must be absolute. */
static int open_home_dir(const char *path) {
    if (!path || path[0] != '/') {
        errno = EINVAL;
        return -1;
    }
    int fd = open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return -1;
    const char *p = path;
    while (*p == '/') p++;
    while (*p) {
        const char *q = p;
        while (*q && *q != '/') q++;
        size_t n = (size_t)(q - p);
        if (n == 0 || (n == 1 && p[0] == '.') ||
            (n == 2 && p[0] == '.' && p[1] == '.')) {
            close(fd);
            errno = EINVAL;
            return -1;
        }
        char name[NAME_MAX + 1];
        if (n > NAME_MAX) {
            close(fd);
            errno = ENAMETOOLONG;
            return -1;
        }
        memcpy(name, p, n);
        name[n] = '\0';
        int next = openat(fd, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        if (next < 0) {
            close(fd);
            return -1;
        }
        close(fd);
        fd = next;
        p = q;
        while (*p == '/') p++;
    }
    return fd;
}

static int owned_directory(int fd, uid_t owner) {
    struct stat st;
    if (fstat(fd, &st) < 0) return -1;
    if (!S_ISDIR(st.st_mode) || st.st_uid != owner) {
        errno = EPERM;
        return -1;
    }
    return 0;
}

/* O_PATH|O_NOFOLLOW pins the symlink inode itself; empty-path readlinkat
 * reads that pinned inode even if its directory entry is concurrently changed. */
#ifdef SATAN_ST_TESTING
/* Compile-time-only race synchronization; absent from production/Android builds. */
static void test_pause_after_open(void) {
    const char *marker = getenv("SATAN_ST_TEST_MARKER");
    if (!marker || !*marker) return;
    int fd = open(marker, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (fd >= 0) close(fd);
    usleep(250000);
}
#endif

static int existing_link_is_target(int dirfd) {
    int fd = openat(dirfd, LINK_NAME, O_PATH | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) return -1;
    struct stat st;
    if (fstat(fd, &st) < 0) {
        int e = errno;
        close(fd);
        errno = e;
        return -1;
    }
    if (!S_ISLNK(st.st_mode)) {
        close(fd);
        errno = EEXIST;
        return -1;
    }
    char value[MAX_LINK_TARGET];
    ssize_t n = readlinkat(fd, "", value, sizeof(value));
    int e = errno;
    close(fd);
    if (n < 0) {
        errno = e;
        return -1;
    }
    size_t expected = sizeof(TARGET) - 1;
    if ((size_t)n == expected && memcmp(value, TARGET, expected) == 0)
        return 1;
    errno = EEXIST;
    return -1;
}

/* Ask the in-process Android Activity. GRANTED is returned only after a fresh
 * Environment.isExternalStorageManager() check by Java (before/after Settings).
 * No cached file/object is accepted as permission authority. */
static int request_android_permission(void) {
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return 0;
    struct timeval timeout = { .tv_sec = 300, .tv_usec = 0 };
    (void)setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    (void)setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));

    struct sockaddr_un address;
    memset(&address, 0, sizeof(address));
    address.sun_family = AF_UNIX;
    static const char socket_name[] = "ncrox.satanachia.satan-st.permission.v1";
    if (sizeof(socket_name) > sizeof(address.sun_path)) {
        close(fd); errno = ENAMETOOLONG; return 0;
    }
    address.sun_path[0] = '\0';
    memcpy(address.sun_path + 1, socket_name, sizeof(socket_name) - 1);
    socklen_t address_length = (socklen_t)(offsetof(struct sockaddr_un, sun_path)
            + 1 + sizeof(socket_name) - 1);
    int connected = 0;
    for (int attempt = 0; attempt < 20; attempt++) {
        if (connect(fd, (struct sockaddr *)&address, address_length) == 0) {
            connected = 1;
            break;
        }
        if (errno != ENOENT && errno != ECONNREFUSED) break;
        struct timespec pause = { .tv_sec = 0, .tv_nsec = 100000000L };
        while (nanosleep(&pause, &pause) < 0 && errno == EINTR) {}
    }
    if (!connected) { close(fd); return 0; }
    static const char request[] = "REQUEST_STORAGE_V1\n";
    size_t sent = 0;
    while (sent < sizeof(request) - 1) {
        ssize_t n = write(fd, request + sent, sizeof(request) - 1 - sent);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) { close(fd); return 0; }
        sent += (size_t)n;
    }
    char response[32];
    size_t used = 0;
    while (used < sizeof(response) - 1) {
        ssize_t n = read(fd, response + used, sizeof(response) - 1 - used);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        used += (size_t)n;
        if (memchr(response, '\n', used)) break;
    }
    close(fd);
    response[used] = '\0';
    return strcmp(response, "GRANTED\n") == 0;
}

int main(void) {
    /* Always ask the app bridge for a fresh OS decision. Cached receipts and
     * environment variables are deliberately ignored. */
    if (!request_android_permission()) {
        fprintf(stderr, "satan-st: acesso não concedido ou ponte indisponível; nada foi alterado\n");
        return 9;
    }
    const char *home = getenv("HOME");
    uid_t uid = geteuid();
    int homefd = open_home_dir(home);
    if (homefd < 0) {
        report_errno("HOME precisa ser um caminho absoluto sem componentes symlink");
        return 2;
    }
    if (owned_directory(homefd, uid) < 0) {
        report_errno("HOME não é diretório de propriedade do usuário efetivo");
        close(homefd);
        return 3;
    }

    if (mkdirat(homefd, STORAGE_NAME, 0700) < 0 && errno != EEXIST) {
        report_errno("não foi possível criar ~/storage");
        close(homefd);
        return 4;
    }

    /* NOFOLLOW rejects a symlink present at lookup time. Holding storagefd
     * pins the directory against subsequent rename/replacement races. */
    int storagefd = openat(homefd, STORAGE_NAME,
                           O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (storagefd < 0) {
        report_errno("~/storage não é um diretório seguro");
        close(homefd);
        return 5;
    }
    if (owned_directory(storagefd, uid) < 0) {
        report_errno("~/storage não pertence ao usuário efetivo");
        close(storagefd);
        close(homefd);
        return 6;
    }
#ifdef SATAN_ST_TESTING
    test_pause_after_open();
#endif

    if (symlinkat(TARGET, storagefd, LINK_NAME) == 0) {
        puts("link ~/storage/shared criado com segurança");
        close(storagefd);
        close(homefd);
        return 0;
    }
    if (errno != EEXIST) {
        report_errno("não foi possível criar ~/storage/shared");
        close(storagefd);
        close(homefd);
        return 7;
    }

    int state = existing_link_is_target(storagefd);
    if (state == 1) {
        puts("link ~/storage/shared já existe; nada alterado");
        close(storagefd);
        close(homefd);
        return 0;
    }
    if (errno == EEXIST)
        fprintf(stderr, "satan-st-safe: ~/storage/shared já existe e não será substituído\n");
    else
        report_errno("não foi possível validar ~/storage/shared");
    close(storagefd);
    close(homefd);
    return 8;
}
