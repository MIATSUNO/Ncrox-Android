#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <string.h>
static void help(void){puts("pkg help | status | list | install <name>\nCatalog is unconfigured. Listing is read-only. Package writes and executable installs are disabled.");}
int main(int argc,char **argv){
 if(argc==1||!strcmp(argv[1],"help")){help();return 0;}
 if(!strcmp(argv[1],"status")&&argc==2){puts("catalog=UNCONFIGURED authenticated=no repositories=none executable_install=disabled local_write=disabled");return 0;}
 if(!strcmp(argv[1],"list")&&argc==2){puts("No managed packages: catalog is unconfigured; local package writes are disabled.");return 0;}
 if(!strcmp(argv[1],"install")){fprintf(stderr,"pkg: remote install disabled (no authenticated catalog)\n");return 3;}
 if(!strcmp(argv[1],"install-local")){fprintf(stderr,"pkg: install-local disabled (unsafe staging/path race risks not accepted)\n");return 3;}
 fprintf(stderr,"pkg: unsupported command/arguments; see pkg help\n");return 2;
}
