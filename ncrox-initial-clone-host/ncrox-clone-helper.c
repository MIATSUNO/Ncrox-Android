#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#if defined(__linux__)
#include <sys/syscall.h>
#endif

#ifndef RENAME_NOREPLACE
#define RENAME_NOREPLACE (1 << 0)
#endif

/* Small Bionic/Linux helper: no shell, no fallback that weakens safety. */
static int rename_noreplace(const char *src, const char *dst) {
#if defined(SYS_renameat2)
    return (int)syscall(SYS_renameat2, AT_FDCWD, src, AT_FDCWD, dst, RENAME_NOREPLACE);
#else
    (void)src; (void)dst; errno = ENOSYS; return -1;
#endif
}

static int run_git(int argc, char **argv) {
    pid_t child;
    int status;
    if (argc < 3) return 64;
    if (setpgid(0, 0) != 0) { perror("setpgid"); return 70; }
    if (printf("NCROX_PID:%ld\n", (long)getpid()) < 0 || fflush(stdout) != 0) return 70;
    child = fork();
    if (child < 0) { perror("fork"); return 70; }
    if (child == 0) {
        execv(argv[2], &argv[2]);
        perror("execv");
        _exit(127);
    }
    while (waitpid(child, &status, 0) < 0) {
        if (errno == EINTR) continue;
        perror("waitpid"); return 70;
    }
    if (WIFSIGNALED(status)) {
        int sig = WTERMSIG(status);
        /* Numeric-only marker: no command, environment, path, or credentials. */
        if (dprintf(STDOUT_FILENO, "NCROX_CHILD_SIGNAL:%d\n", sig) < 0) return 70;
        return 128 + sig;
    }
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    return 70;
}

static int signal_group(int argc, char **argv) {
    char *end = NULL;
    long value;
    int sig;
    if (argc != 4) return 64;
    errno = 0; value = strtol(argv[2], &end, 10);
    if (errno || !end || *end || value <= 1 || value > 0x7fffffffL) return 64;
    if (!strcmp(argv[3], "TERM")) sig = SIGTERM;
    else if (!strcmp(argv[3], "KILL")) sig = SIGKILL;
    else return 64;
    if (kill(-(pid_t)value, sig) == 0 || errno == ESRCH) return 0;
    perror("killpg"); return 70;
}

int main(int argc, char **argv) {
    if (argc >= 2 && !strcmp(argv[1], "--run")) return run_git(argc, argv);
    if (argc >= 2 && !strcmp(argv[1], "--signal-group")) return signal_group(argc, argv);
    if (argc == 4 && !strcmp(argv[1], "--rename-noreplace")) {
        if (rename_noreplace(argv[2], argv[3]) == 0) return 0;
        perror("renameat2(RENAME_NOREPLACE)"); return 73;
    }
    fprintf(stderr, "usage: helper --run <program> [args...] | --signal-group <pid> TERM|KILL | --rename-noreplace <src> <dst>\n");
    return 64;
}
