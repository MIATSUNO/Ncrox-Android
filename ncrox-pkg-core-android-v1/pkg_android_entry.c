/* Android-only, fail-closed front end to the pinned pkg core. */
#define main ncrox_pkg_core_main
#include "../ncrox-pkg-core-v2/pkg_core.c"
#undef main

int main(int argc, char **argv) {
    if (argc == 2 && (!strcmp(argv[1], "abi") || !strcmp(argv[1], "status") || !strcmp(argv[1], "list")))
        return ncrox_pkg_core_main(argc, argv);
    if (argc == 1 || (argc == 2 && !strcmp(argv[1], "help"))) {
        puts("pkg status | abi | list");
        puts("Android initial mode: read-only status/list/abi; installation and removal are disabled.");
        puts("No trusted catalog is configured; executable installs remain disabled.");
        return 0;
    }
    fprintf(stderr, "pkg: Android initial mode supports status, abi, and list only; install/remove disabled\n");
    return 3;
}
