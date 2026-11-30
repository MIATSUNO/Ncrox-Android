}
static int write_all(int fd,const void*p,size_t n){const unsigned char*b=p;while(n){ssize_t w=write(fd,b,n);if(w<0){if(errno==EINTR)continue;return-1;}if(!w){errno=EIO;return-1;}b+=w;n-=(size_t)w;}return 0;}
static int copy_hash(int in,int out,char hex[65],uint64_t*len){Sha256 s;unsigned char b[32768],d[32];uint64_t total=0;sha_init(&s);if(lseek(in,0,SEEK_SET)<0)return-1;for(;;){ssize_t n=read(in,b,sizeof b);if(n<0){if(errno==EINTR)continue;return-1;}if(!n)break;total+=(uint64_t)n;if(total>MAX_PACKAGE){errno=EFBIG;return-1;}sha_update(&s,b,(size_t)n);if(write_all(out,b,(size_t)n)<0)return-1;}sha_final(&s,d);hex_digest(d,hex);if(len)*len=total;return 0;}
static int save_receipt(int d,const Record*r){char b[320];int n=snprintf(b,sizeof b,"SATANACHIA-PKG-RECEIPT-V1\n%s\t%s\t%s\t%" PRIu64 "\t%s\n",r->id,r->version,r->abi,r->size,r->hex);if(n<0||(size_t)n>=sizeof b){errno=EOVERFLOW;return-1;}int f=openat(d,".receipt.tmp",O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW,0600);if(f<0)return-1;int ok=write_all(f,b,(size_t)n)==0&&fsync(f)==0,e=errno;if(close(f)<0)ok=0;if(ok&&linkat(d,".receipt.tmp",d,RECEIPT,0)<0)ok=0;e=errno;unlinkat(d,".receipt.tmp",0);errno=e;return ok?0:-1;}
static int install_pkg(int base,const char *id,const char *version,const char *src) {
  if(!safe_id(id)||!safe_version(version)){fprintf(stderr,"pkg: invalid id/version\n");return 2;}
  Record records[MAX_RECORDS];size_t count=0;
  if(load_catalog(base,records,&count)<0){fprintf(stderr,"pkg: authenticated catalog unavailable or invalid; install blocked\n");return 3;}
  const Record *item=find_record(records,count,id,version);
  if(!item){fprintf(stderr,"pkg: package/version is not in authenticated catalog\n");return 3;}
  Record rec=*item;int in=open(src,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
  if(in<0){perror("pkg: package file");return 1;}
  struct stat st;
  if(fstat(in,&st)<0||!S_ISREG(st.st_mode)||st.st_size<0||(uint64_t)st.st_size!=rec.size){fprintf(stderr,"pkg: package must be regular and match catalog size\n");close(in);return 1;}
  char src_hash[65];uint64_t src_size=0;
  if(digest_fd(in,src_hash,&src_size)<0||src_size!=rec.size||strcmp(src_hash,rec.hex)||!elf_ok(in)){fprintf(stderr,"pkg: package hash/size/ELF ABI mismatch\n");close(in);return 3;}
  if(lseek(in,0,SEEK_SET)<0){close(in);return 1;}
  static const char *const parts[]={"libexec","satanachia","packages"};
  int root=open_chain(base,parts,3,1);
  if(root<0){perror("pkg: unsafe install root");close(in);return 1;}
  int idfd=open_dir(root,id,1);
  if(idfd<0){perror("pkg: package directory");close(root);close(in);return 1;}
  char stage[96];int made=0;
  for(unsigned i=0;i<32;i++){
    int z=snprintf(stage,sizeof stage,".stage.%ld.%u",(long)getpid(),i);
    if(z<0||(size_t)z>=sizeof stage){errno=EOVERFLOW;break;}
    if(mkdirat(idfd,stage,0700)==0){made=1;break;}
    if(errno!=EEXIST)break;
  }
  if(!made){perror("pkg: cannot create private staging directory");close(idfd);close(root);close(in);return 1;}
  int d=openat(idfd,stage,O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);
  if(d<0){perror("pkg: cannot open private staging directory");unlinkat(idfd,stage,AT_REMOVEDIR);close(idfd);close(root);close(in);return 1;}
  int out=openat(d,".payload.tmp",O_RDWR|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW,0600);
  int ok=out>=0;char copied_hash[65];uint64_t copied_size=0;
  if(ok&&(copy_hash(in,out,copied_hash,&copied_size)<0||copied_size!=rec.size||strcmp(copied_hash,rec.hex)||!elf_ok(out)||fchmod(out,0700)<0||fsync(out)<0))ok=0;
  int saved=errno;if(out>=0&&close(out)<0)ok=0;close(in);
  if(ok&&linkat(d,".payload.tmp",d,id,0)<0)ok=0;
  unlinkat(d,".payload.tmp",0);
  if(ok&&save_receipt(d,&rec)<0)ok=0;
  if(ok&&fsync(d)<0)ok=0;
  if(ok&&rename_noreplace(idfd,stage,idfd,version)<0)ok=0;
  if(!ok){saved=errno;unlinkat(d,id,0);unlinkat(d,RECEIPT,0);unlinkat(d,".receipt.tmp",0);close(d);unlinkat(idfd,stage,AT_REMOVEDIR);close(idfd);close(root);errno=saved;perror("pkg: transaction failed; no version committed");return 1;}
  close(d);
  if(fsync(idfd)<0){perror("pkg: installed but parent-directory durability check failed");close(idfd);close(root);return 1;}
  close(idfd);close(root);
  printf("Installed authenticated native package %s %s (%s); atomic immutable version\n",id,version,PKG_ABI);
  return 0;
}
static int read_receipt(int d,Record*r){char b[384];size_t n=0;int f=openat(d,RECEIPT,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);if(f<0)return-1;struct stat st;if(fstat(f,&st)<0||!S_ISREG(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&0777)!=0600||st.st_nlink!=1||st.st_size<1||st.st_size>=(off_t)sizeof b){close(f);return-1;}n=(size_t)st.st_size;size_t got=0;while(got<n){if(got>=sizeof b || n>=sizeof b){close(f);return-1;}size_t remain=n-got;if(remain>sizeof b-got){close(f);return-1;}ssize_t z=read(f,b+got,remain);if(z<0&&errno==EINTR)continue;if(z<=0||(size_t)z>remain){close(f);return-1;}got+=(size_t)z;}close(f);b[n]=0;const char head[]="SATANACHIA-PKG-RECEIPT-V1\n";if(n<sizeof head-1||memcmp(b,head,sizeof head-1))return-1;char*p=b+sizeof head-1,*nl=strchr(p,'\n');if(!nl||nl[1])return-1;*nl=0;char*flds[5];size_t nf=1;flds[0]=p;for(char*q=p;*q;q++)if(*q=='\t'){*q=0;if(nf>=5)return-1;flds[nf++]=q+1;}if(nf!=5||!safe_id(flds[0])||!safe_version(flds[1])||strcmp(flds[2],PKG_ABI)||!safe_hex(flds[4]))return-1;uint64_t z;if(parse_size(flds[3],&z)<0)return-1;strcpy(r->id,flds[0]);strcpy(r->version,flds[1]);strcpy(r->abi,flds[2]);r->size=z;strcpy(r->hex,flds[4]);return 0;}
static int verify_file(int d,const Record*r){int f=openat(d,r->id,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);if(f<0)return-1;struct stat st;char h[65];uint64_t n;int ok=fstat(f,&st)==0&&S_ISREG(st.st_mode)&&st.st_uid==geteuid()&&(st.st_mode&0777)==0700&&st.st_nlink==1&&digest_fd(f,h,&n)==0&&n==r->size&&!strcmp(h,r->hex)&&elf_ok(f);int e=errno;close(f);errno=e;return ok?0:-1;}
static int open_version(int base,const char*id,const char*v,int*idfdout){static const char*const p[]={"libexec","satanachia","packages"};int root=open_chain(base,p,3,0);if(root<0)return-1;int idfd=open_dir(root,id,0);close(root);if(idfd<0)return-1;int d=open_dir(idfd,v,0);if(d<0){int e=errno;close(idfd);errno=e;return-1;}*idfdout=idfd;return d;}
static int dir_exact(int d,const char*id){int x=dup(d);if(x<0)return 0;DIR*dir=fdopendir(x);if(!dir){close(x);return 0;}int a=0,b=0,ok=1;struct dirent*e;while((e=readdir(dir))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;if(!strcmp(e->d_name,id))a=1;else if(!strcmp(e->d_name,RECEIPT))b=1;else ok=0;}closedir(dir);return ok&&a&&b;}
static int remove_pkg(int base,const char *id,const char *version) {
  if(!safe_id(id)||!safe_version(version))return 2;
  int idfd=-1,d=open_version(base,id,version,&idfd);
  if(d<0){fprintf(stderr,"pkg: installed version not found\n");return 1;}
  Record r;
  if(read_receipt(d,&r)<0||strcmp(r.id,id)||strcmp(r.version,version)||verify_file(d,&r)<0||!dir_exact(d,id)){
    fprintf(stderr,"pkg: ownership/hash/directory validation failed; refusing removal\n");close(d);close(idfd);return 3;
  }
  char tomb[96];int moved=0;
  for(unsigned i=0;i<32;i++){
    int z=snprintf(tomb,sizeof tomb,".removed.%ld.%u",(long)getpid(),i);
    if(z<0||(size_t)z>=sizeof tomb){errno=EOVERFLOW;break;}
    if(rename_noreplace(idfd,version,idfd,tomb)==0){moved=1;break;}
    if(errno!=EEXIST)break;
  }
  if(!moved){perror("pkg: atomic removal unavailable; package left in place");close(d);close(idfd);return 1;}
  int durable=fsync(idfd)==0;
  int clean=(unlinkat(d,id,0)==0&&unlinkat(d,RECEIPT,0)==0);
  close(d);
  if(clean&&unlinkat(idfd,tomb,AT_REMOVEDIR)<0)clean=0;
  close(idfd);
  if(!durable)fprintf(stderr,"pkg: removal committed atomically; parent fsync warning\n");
  if(!clean)fprintf(stderr,"pkg: removal committed; hidden tombstone cleanup is incomplete\n");
  printf("Removed verified package %s %s atomically; other versions untouched\n",id,version);
  return 0;
}
static int list_pkg(int base){static const char*const p[]={"libexec","satanachia","packages"};int root=open_chain(base,p,3,0);if(root<0){puts("No installed packages.");return 0;}int x=dup(root);DIR*dir=fdopendir(x);if(!dir){close(x);close(root);return 1;}int shown=0;struct dirent*e;while((e=readdir(dir))){if(!safe_id(e->d_name))continue;int idfd=open_dir(root,e->d_name,0);if(idfd<0)continue;int y=dup(idfd);DIR*vd=fdopendir(y);if(vd){struct dirent*ve;while((ve=readdir(vd))){if(!safe_version(ve->d_name))continue;int d=open_dir(idfd,ve->d_name,0);if(d<0)continue;Record r;if(read_receipt(d,&r)==0&&!strcmp(r.id,e->d_name)&&!strcmp(r.version,ve->d_name)&&verify_file(d,&r)==0){printf("%s %s verified-native\n",r.id,r.version);shown++;}close(d);}closedir(vd);}else close(y);close(idfd);}closedir(dir);close(root);if(!shown)puts("No verified packages installed.");return 0;}
static int status(int base){if(!pin_valid()){puts("catalog=UNCONFIGURED authenticated=no repositories=none executable_install=disabled");return 0;}Record r[MAX_RECORDS];size_t n=0;if(load_catalog(base,r,&n)<0){puts("catalog=INVALID_OR_MISSING authenticated=no repositories=none executable_install=disabled");return 0;}printf("catalog=PINNED_SHA256 authenticated=yes repositories=none abi=%s entries=%zu remote_fetch=disabled\n",PKG_ABI,n);return 0;}
static void help(void){puts("pkg status | abi | list | install <id> <version> <native-elf-file> | remove <id> <version>\nCatalog v1 is authenticated by a SHA-256 pin compiled into this binary.\nOnly hash-matched ELF64 little-endian files for this ABI are installable.\nVersions are immutable; updates add versions. Network fetch and scripts are disabled.");}
int main(int argc,char**argv){if(argc==1||!strcmp(argv[1],"help")){help();return 0;}if(!strcmp(argv[1],"abi")&&argc==2){puts(PKG_ABI);return 0;}if(!strcmp(argv[1],"status")&&argc==2){int b=prefix_fd();if(b<0){puts("catalog=INVALID_OR_MISSING authenticated=no repositories=none executable_install=disabled");return 0;}int r=status(b);close(b);return r;}if(!strcmp(argv[1],"install")&&argc==5){int b=prefix_fd();if(b<0){perror("pkg: invalid PREFIX");return 1;}int r=install_pkg(b,argv[2],argv[3],argv[4]);close(b);return r;}if(!strcmp(argv[1],"remove")&&argc==4){int b=prefix_fd();if(b<0)return 1;int r=remove_pkg(b,argv[2],argv[3]);close(b);return r;}if(!strcmp(argv[1],"list")&&argc==2){int b=prefix_fd();if(b<0)return 1;int r=list_pkg(b);close(b);return r;}if(!strcmp(argv[1],"install")||!strcmp(argv[1],"upgrade")){fprintf(stderr,"pkg: network and unauthenticated install are disabled\n");return 3;}fprintf(stderr,"pkg: invalid command; see pkg help\n");return 2;}
