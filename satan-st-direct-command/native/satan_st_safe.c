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
#ifndef SO_PEERCRED
#error "SO_PEERCRED is required to authenticate the permission bridge"
#endif

#define TARGET "/storage/emulated/0"
#define STORAGE_NAME "storage"
#define LINK_NAME "shared"
#define MAX_LINK_TARGET 256
#define SOCKET_NAME "ncrox.satanachia.satan-st.permission.v1"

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
    if (!S_ISDIR(st.st_mode) || st.st_uid != owner || (st.st_mode & 0022) != 0) {
        errno = EPERM;
        return -1;
    }
    return 0;
}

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

static int authenticate_bridge(int fd) {
    struct ucred peer;
    socklen_t length = sizeof(peer);
    memset(&peer, 0, sizeof(peer));
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &length) < 0) return 0;
    /* Kernel peer credentials, not /proc or a socket reply, authenticate the server. */
    if (length != sizeof(peer) || peer.pid <= 0 || peer.uid != getuid() || peer.uid != geteuid()) {
        errno = EACCES;
        return 0;
    }
    return 1;
}

/* Require the bridge to close after one exact response; suffixes are rejected. */
static int read_exact_grant(int fd) {
    char response[32];
    size_t used = 0;
    for (;;) {
        if (used == sizeof(response)) return 0;
        ssize_t n = read(fd, response + used, sizeof(response) - used);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) return 0;
        if (n == 0) break;
        used += (size_t)n;
    }
    return used == sizeof("GRANTED\n") - 1 &&
            memcmp(response, "GRANTED\n", sizeof("GRANTED\n") - 1) == 0;
}

static int request_android_permission(void) {
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return 0;
    struct timeval timeout = { .tv_sec = 300, .tv_usec = 0 };
    if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) < 0 ||
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) < 0) {
        close(fd);
        return 0;
    }

    struct sockaddr_un address;
    memset(&address, 0, sizeof(address));
    address.sun_family = AF_UNIX;
    static const char socket_name[] = SOCKET_NAME;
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
    if (!authenticate_bridge(fd)) { close(fd); return 0; }

    static const char request[] = "REQUEST_STORAGE_V1\n";
    size_t sent = 0;
    while (sent < sizeof(request) - 1) {
        ssize_t n = write(fd, request + sent, sizeof(request) - 1 - sent);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) { close(fd); return 0; }
        sent += (size_t)n;
    }
    int granted = read_exact_grant(fd);
    close(fd);
    return granted;
}

static int inspect_regular_executable(const char *path) {
    if (!path || path[0] != '/') { errno = EINVAL; return -1; }
    const char *slash = strrchr(path, '/');
    if (!slash || slash == path || slash[1] == '\0') { errno = EINVAL; return -1; }
    size_t parent_len = (size_t)(slash - path);
    if (parent_len >= PATH_MAX) { errno = ENAMETOOLONG; return -1; }
    char parent[PATH_MAX];
    memcpy(parent, path, parent_len);
    parent[parent_len] = '\0';
    if (strcmp(slash + 1, "libsatan-st.so") != 0) { errno = EINVAL; return -1; }
    int dirfd = open_home_dir(parent);
    if (dirfd < 0) return -1;
    int fd = openat(dirfd, slash + 1, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    int saved = errno;
    close(dirfd);
    if (fd < 0) { errno = saved; return -1; }
    struct stat target, self;
    int result = fstat(fd, &target);
    if (result == 0) result = stat("/proc/self/exe", &self);
    saved = errno;
    close(fd);
    if (result < 0) { errno = saved; return -1; }
    /* Trust only the running executable, even when Android owns the file. */
    if (!S_ISREG(target.st_mode) || (target.st_mode & 0111) == 0 ||
        (target.st_mode & 0022) != 0 || target.st_dev != self.st_dev ||
        target.st_ino != self.st_ino) { errno = EPERM; return -1; }
    return 0;
}

static int install_alias(const char *home, const char *native_command) {
    if (!native_command || native_command[0] != '/') { errno = EINVAL; return 1; }
    if (inspect_regular_executable(native_command) < 0) {
        report_errno("native helper path is not a regular executable");
        return 1;
    }

    int homefd = open_home_dir(home);
    if (homefd < 0 || owned_directory(homefd, geteuid()) < 0) {
        report_errno("HOME is not a safe app-private directory");
        if (homefd >= 0) close(homefd);
        return 1;
    }
    if (mkdirat(homefd, "bin", 0700) < 0 && errno != EEXIST) {
        report_errno("could not create HOME/bin");
        close(homefd);
        return 1;
    }
    int binfd = openat(homefd, "bin", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (binfd < 0 || owned_directory(binfd, geteuid()) < 0) {
        report_errno("HOME/bin is not a safe directory");
        if (binfd >= 0) close(binfd);
        close(homefd);
        return 1;
    }
    if (symlinkat(native_command, binfd, "satan-st") < 0) {
        if (errno != EEXIST) {
            report_errno("could not create HOME/bin/satan-st");
            close(binfd); close(homefd); return 1;
        }
        struct stat link_st;
        char link_value[PATH_MAX];
        ssize_t n = readlinkat(binfd, "satan-st", link_value, sizeof(link_value));
        if (fstatat(binfd, "satan-st", &link_st, AT_SYMLINK_NOFOLLOW) < 0 ||
            !S_ISLNK(link_st.st_mode) || n != (ssize_t)strlen(native_command) ||
            memcmp(link_value, native_command, (size_t)n) != 0) {
            fprintf(stderr, "satan-st: existing HOME/bin/satan-st preserved\n");
            close(binfd); close(homefd); return 1;
        }
    }
    close(binfd);
    close(homefd);
    return 0;
}

int main(int argc, char **argv) {
    /* No-write runtime probe: verifies the packaged ELF can actually execute. */
    if (argc == 2 && strcmp(argv[1], "--self-check") == 0) return 0;
    /* Install only with a fresh directory-FD/symlinkat path; never overwrite. */
    if (argc == 4 && strcmp(argv[1], "--install-alias") == 0)
        return install_alias(argv[2], argv[3]);
    if (argc != 1) {
        fprintf(stderr, "satan-st: unsupported invocation\n");
        return 2;
    }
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
        report_errno("HOME não é diretório seguro de propriedade do usuário efetivo");
        close(homefd);
        return 3;
    }

    if (mkdirat(homefd, STORAGE_NAME, 0700) < 0 && errno != EEXIST) {
        report_errno("não foi possível criar ~/storage");
        close(homefd);
        return 4;
    }
    int storagefd = openat(homefd, STORAGE_NAME,
                           O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (storagefd < 0) {
        report_errno("~/storage não é um diretório seguro");
        close(homefd);
        return 5;
    }
    if (owned_directory(storagefd, uid) < 0) {
        report_errno("~/storage não pertence ao usuário ou permite escrita insegura");
        close(storagefd);
        close(homefd);
        return 6;
    }
#ifdef SATAN_ST_TESTING
    test_pause_after_open();
#endif
    if (symlinkat(TARGET, storagefd, LINK_NAME) == 0) {
        puts("link ~/storage/shared criado com segurança");
        close(storagefd); close(homefd); return 0;
    }
    if (errno != EEXIST) {
        report_errno("não foi possível criar ~/storage/shared");
        close(storagefd); close(homefd); return 7;
    }
    int state = existing_link_is_target(storagefd);
    if (state == 1) {
        puts("link ~/storage/shared já existe; nada alterado");
        close(storagefd); close(homefd); return 0;
    }
    if (errno == EEXIST)
        fprintf(stderr, "satan-st-safe: ~/storage/shared já existe e não será substituído\n");
    else
        report_errno("não foi possível validar ~/storage/shared");
    close(storagefd); close(homefd); return 8;
}
