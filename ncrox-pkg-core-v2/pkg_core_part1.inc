#define _GNU_SOURCE
#define _POSIX_C_SOURCE 200809L
#define _XOPEN_SOURCE 700
#include <dirent.h>
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/syscall.h>
#include <unistd.h>
#ifndef PKG_CATALOG_SHA256
#define PKG_CATALOG_SHA256 "0000000000000000000000000000000000000000000000000000000000000000"
#endif
#ifndef PKG_ABI
#define PKG_STRINGIFY_INNER(x) #x
#define PKG_STRINGIFY(x) PKG_STRINGIFY_INNER(x)
#if defined(__ANDROID__) && (defined(__arm__) || defined(__i386__))
#error 32-bit Android ELF is not implemented; build a supported 64-bit target
#elif defined(__ANDROID__) && defined(__ANDROID_API__) && defined(__aarch64__)
#define PKG_ABI "aarch64-android-api" PKG_STRINGIFY(__ANDROID_API__)
#elif defined(__ANDROID__) && defined(__ANDROID_API__) && defined(__x86_64__)
#define PKG_ABI "x86_64-android-api" PKG_STRINGIFY(__ANDROID_API__)
#elif defined(__ANDROID__)
#error Android ABI must include a defined __ANDROID_API__ and supported 64-bit architecture
#elif defined(__aarch64__)
#define PKG_ABI "aarch64-linux"
#elif defined(__x86_64__)
#define PKG_ABI "x86_64-linux"
#elif defined(__arm__)
#define PKG_ABI "armv7-linux"
#else
#define PKG_ABI "unknown-abi"
#endif
#endif
#define MAX_CATALOG 65536U
#define MAX_RECORDS 256U
#define MAX_PACKAGE (64ULL * 1024ULL * 1024ULL)
#define RECEIPT "receipt.v1"
typedef struct { uint32_t h[8]; uint64_t bits; unsigned char block[64]; size_t used; } Sha256;
typedef struct { char id[65], version[65], abi[48], hex[65]; uint64_t size; } Record;
static const uint32_t K[64]={0x428a2f98U,0x71374491U,0xb5c0fbcfU,0xe9b5dba5U,0x3956c25bU,0x59f111f1U,0x923f82a4U,0xab1c5ed5U,0xd807aa98U,0x12835b01U,0x243185beU,0x550c7dc3U,0x72be5d74U,0x80deb1feU,0x9bdc06a7U,0xc19bf174U,0xe49b69c1U,0xefbe4786U,0x0fc19dc6U,0x240ca1ccU,0x2de92c6fU,0x4a7484aaU,0x5cb0a9dcU,0x76f988daU,0x983e5152U,0xa831c66dU,0xb00327c8U,0xbf597fc7U,0xc6e00bf3U,0xd5a79147U,0x06ca6351U,0x14292967U,0x27b70a85U,0x2e1b2138U,0x4d2c6dfcU,0x53380d13U,0x650a7354U,0x766a0abbU,0x81c2c92eU,0x92722c85U,0xa2bfe8a1U,0xa81a664bU,0xc24b8b70U,0xc76c51a3U,0xd192e819U,0xd6990624U,0xf40e3585U,0x106aa070U,0x19a4c116U,0x1e376c08U,0x2748774cU,0x34b0bcb5U,0x391c0cb3U,0x4ed8aa4aU,0x5b9cca4fU,0x682e6ff3U,0x748f82eeU,0x78a5636fU,0x84c87814U,0x8cc70208U,0x90befffaU,0xa4506cebU,0xbef9a3f7U,0xc67178f2U};
static uint32_t rr(uint32_t x,unsigned n){return(x>>n)|(x<<(32U-n));}
static void sha_block(Sha256*s,const unsigned char*p){uint32_t w[64],a,b,c,d,e,f,g,h;for(unsigned i=0;i<16;i++)w[i]=((uint32_t)p[i*4]<<24)|((uint32_t)p[i*4+1]<<16)|((uint32_t)p[i*4+2]<<8)|p[i*4+3];for(unsigned i=16;i<64;i++){uint32_t x=rr(w[i-15],7)^rr(w[i-15],18)^(w[i-15]>>3),y=rr(w[i-2],17)^rr(w[i-2],19)^(w[i-2]>>10);w[i]=w[i-16]+x+w[i-7]+y;}a=s->h[0];b=s->h[1];c=s->h[2];d=s->h[3];e=s->h[4];f=s->h[5];g=s->h[6];h=s->h[7];for(unsigned i=0;i<64;i++){uint32_t x=rr(e,6)^rr(e,11)^rr(e,25),ch=(e&f)^(~e&g),t1=h+x+ch+K[i]+w[i],y=rr(a,2)^rr(a,13)^rr(a,22),maj=(a&b)^(a&c)^(b&c),t2=y+maj;h=g;g=f;f=e;e=d+t1;d=c;c=b;b=a;a=t1+t2;}s->h[0]+=a;s->h[1]+=b;s->h[2]+=c;s->h[3]+=d;s->h[4]+=e;s->h[5]+=f;s->h[6]+=g;s->h[7]+=h;}
static void sha_init(Sha256*s){static const uint32_t iv[8]={0x6a09e667U,0xbb67ae85U,0x3c6ef372U,0xa54ff53aU,0x510e527fU,0x9b05688cU,0x1f83d9abU,0x5be0cd19U};memcpy(s->h,iv,sizeof iv);s->bits=0;s->used=0;}
static void sha_update(Sha256*s,const void*data,size_t n){const unsigned char*p=data;while(n){size_t z=64U-s->used;if(z>n)z=n;memcpy(s->block+s->used,p,z);s->used+=z;p+=z;n-=z;if(s->used==64U){sha_block(s,s->block);s->bits+=512U;s->used=0;}}}
static void sha_final(Sha256*s,unsigned char out[32]){uint64_t total=s->bits+(uint64_t)s->used*8U;s->block[s->used++]=0x80;if(s->used>56U){while(s->used<64U)s->block[s->used++]=0;sha_block(s,s->block);s->used=0;}while(s->used<56U)s->block[s->used++]=0;for(int i=7;i>=0;i--)s->block[s->used++]=(unsigned char)(total>>(i*8));sha_block(s,s->block);for(unsigned i=0;i<8;i++){out[i*4]=(unsigned char)(s->h[i]>>24);out[i*4+1]=(unsigned char)(s->h[i]>>16);out[i*4+2]=(unsigned char)(s->h[i]>>8);out[i*4+3]=(unsigned char)s->h[i];}}
static void hex_digest(const unsigned char d[32],char out[65]){static const char x[]="0123456789abcdef";for(unsigned i=0;i<32;i++){out[i*2]=x[d[i]>>4];out[i*2+1]=x[d[i]&15];}out[64]='\0';}
static int digest_fd(int fd,char out[65],uint64_t*length){Sha256 s;unsigned char b[32768],d[32];uint64_t n=0;sha_init(&s);if(lseek(fd,0,SEEK_SET)<0)return-1;for(;;){ssize_t r=read(fd,b,sizeof b);if(r<0){if(errno==EINTR)continue;return-1;}if(!r)break;n+=(uint64_t)r;if(n>MAX_PACKAGE){errno=EFBIG;return-1;}sha_update(&s,b,(size_t)r);}sha_final(&s,d);hex_digest(d,out);if(length)*length=n;return lseek(fd,0,SEEK_SET)<0?-1:0;}
static void digest_mem(const void*p,size_t n,char out[65]){Sha256 s;unsigned char d[32];sha_init(&s);sha_update(&s,p,n);sha_final(&s,d);hex_digest(d,out);}
static int pin_valid(void){if(strlen(PKG_CATALOG_SHA256)!=64)return 0;for(size_t i=0;i<64;i++)if(!((PKG_CATALOG_SHA256[i]>='0'&&PKG_CATALOG_SHA256[i]<='9')||(PKG_CATALOG_SHA256[i]>='a'&&PKG_CATALOG_SHA256[i]<='f')))return 0;return strspn(PKG_CATALOG_SHA256,"0")!=64;}
static int safe_id(const char*s){size_t n=strlen(s);if(!n||n>64||s[0]<'a'||s[0]>'z')return 0;for(size_t i=0;i<n;i++)if(!((s[i]>='a'&&s[i]<='z')||(s[i]>='0'&&s[i]<='9')||s[i]=='.'||s[i]=='_'||s[i]=='-'))return 0;return 1;}
static int safe_version(const char*s){size_t n=strlen(s);if(!n||n>64||!((s[0]>='A'&&s[0]<='Z')||(s[0]>='a'&&s[0]<='z')||(s[0]>='0'&&s[0]<='9')))return 0;for(size_t i=0;i<n;i++)if(!((s[i]>='A'&&s[i]<='Z')||(s[i]>='a'&&s[i]<='z')||(s[i]>='0'&&s[i]<='9')||s[i]=='.'||s[i]=='_'||s[i]=='+'||s[i]=='-'))return 0;return 1;}
static int parse_size(const char *s,uint64_t *out){if(!s[0]||(s[0]=='0'&&s[1]))return-1;uint64_t n=0;for(size_t i=0;s[i];i++){if(s[i]<'0'||s[i]>'9')return-1;unsigned d=(unsigned)(s[i]-'0');if(n>(MAX_PACKAGE-d)/10U)return-1;n=n*10U+d;}if(!n)return-1;*out=n;return 0;}
static int safe_hex(const char*s){if(strlen(s)!=64)return 0;for(size_t i=0;i<64;i++)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f')))return 0;return 1;}
static int prefix_fd(void){const char*p=getenv("PREFIX");char*real;if(!p||p[0]!='/'){errno=EINVAL;return-1;}real=realpath(p,NULL);if(!real)return-1;int fd=open(real,O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);free(real);if(fd<0)return-1;struct stat st;if(fstat(fd,&st)<0){int e=errno;close(fd);errno=e;return-1;}if(!S_ISDIR(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&0022)){close(fd);errno=EPERM;return-1;}return fd;}
static int open_dir(int parent,const char*name,int create){if(create&&mkdirat(parent,name,0700)<0&&errno!=EEXIST)return-1;int fd=openat(parent,name,O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);if(fd<0)return-1;struct stat st;if(fstat(fd,&st)<0||!S_ISDIR(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&0022)){int e=errno?errno:EPERM;close(fd);errno=e;return-1;}return fd;}
static int open_chain(int base,const char*const*parts,size_t n,int create){int cur=dup(base);if(cur<0)return-1;for(size_t i=0;i<n;i++){int next=open_dir(cur,parts[i],create),e=errno;close(cur);if(next<0){errno=e;return-1;}cur=next;}return cur;}
static int rename_noreplace(int olddir,const char *oldname,int newdir,const char *newname) {
#if defined(SYS_renameat2)
  return (int)syscall(SYS_renameat2,olddir,oldname,newdir,newname,1U);
#elif defined(__NR_renameat2)
  return (int)syscall(__NR_renameat2,olddir,oldname,newdir,newname,1U);
#else
  (void)olddir;(void)oldname;(void)newdir;(void)newname;errno=ENOSYS;return -1;
#endif
}
static int catalog_fd(int base){static const char*const d[]={"etc","satanachia"};int dir=open_chain(base,d,2,0);if(dir<0)return-1;int fd=openat(dir,"packages.catalog",O_RDONLY|O_CLOEXEC|O_NOFOLLOW),e=errno;close(dir);errno=e;return fd;}
static int parse_catalog(const char*buf,size_t len,Record*r,size_t*count){const char head[]="SATANACHIA-PKG-CATALOG-V1\n";if(len<sizeof(head)-1||memcmp(buf,head,sizeof(head)-1)||buf[len-1]!='\n'||memchr(buf,'\r',len)||memchr(buf,'\0',len))return-1;size_t n=0,pos=sizeof(head)-1;while(pos<len){size_t end=pos;while(end<len&&buf[end]!='\n')end++;if(end==pos||n>=MAX_RECORDS)return-1;char line[320];size_t ln=end-pos;if(ln>=sizeof line)return-1;memcpy(line,buf+pos,ln);line[ln]=0;char*f[5];size_t nf=1;f[0]=line;for(size_t i=0;i<ln;i++)if(line[i]=='\t'){line[i]=0;if(nf>=5)return-1;f[nf++]=line+i+1;}if(nf!=5||!safe_id(f[0])||!safe_version(f[1])||strcmp(f[2],PKG_ABI)||!safe_hex(f[4])||strlen(f[2])>=sizeof r[n].abi)return-1;uint64_t z;if(parse_size(f[3],&z)<0)return-1;strcpy(r[n].id,f[0]);strcpy(r[n].version,f[1]);strcpy(r[n].abi,f[2]);r[n].size=z;strcpy(r[n].hex,f[4]);for(size_t j=0;j<n;j++)if(!strcmp(r[j].id,r[n].id)&&!strcmp(r[j].version,r[n].version))return-1;n++;pos=end+1;}if(!n)return-1;*count=n;return 0;}
static int load_catalog(int base,Record*r,size_t*count){if(!pin_valid()){errno=ENOKEY;return-1;}int fd=catalog_fd(base);if(fd<0)return-1;struct stat st;if(fstat(fd,&st)<0||!S_ISREG(st.st_mode)||st.st_size<1||(uint64_t)st.st_size>MAX_CATALOG){int e=errno?errno:EFBIG;close(fd);errno=e;return-1;}char buf[MAX_CATALOG+1];size_t used=0;while(used<(size_t)st.st_size){ssize_t z=read(fd,buf+used,(size_t)st.st_size-used);if(z<0){if(errno==EINTR)continue;int e=errno;close(fd);errno=e;return-1;}if(!z){close(fd);errno=EIO;return-1;}used+=(size_t)z;}close(fd);buf[used]=0;char hash[65];digest_mem(buf,used,hash);if(strcmp(hash,PKG_CATALOG_SHA256)){errno=EKEYREJECTED;return-1;}return parse_catalog(buf,used,r,count);}
static const Record*find_record(const Record*r,size_t n,const char*id,const char*v){for(size_t i=0;i<n;i++)if(!strcmp(r[i].id,id)&&!strcmp(r[i].version,v))return&r[i];return NULL;}
static int pread_full(int fd,void *buffer,size_t size,off_t offset) {
  unsigned char *p=buffer;
  while(size){ssize_t n=pread(fd,p,size,offset);if(n<0){if(errno==EINTR)continue;return-1;}if(n==0){errno=EIO;return-1;}p+=(size_t)n;size-=(size_t)n;offset+=n;}
  return 0;
}
static const char *expected_interp(void) {
#if defined(__ANDROID__) && (defined(__aarch64__) || defined(__x86_64__))
  return "/system/bin/linker64";
#elif defined(__ANDROID__)
  return "/system/bin/linker";
#elif defined(__x86_64__)
  return "/lib64/ld-linux-x86-64.so.2";
#elif defined(__aarch64__)
  return "/lib/ld-linux-aarch64.so.1";
#elif defined(__arm__)
  return "/lib/ld-linux-armhf.so.3";
#else
  return NULL;
#endif
}
static int file_range(uint64_t offset,uint64_t length,uint64_t file_size){
  return offset<=file_size&&length<=file_size-offset;
}
static int elf_ok(int fd) {
  Elf64_Ehdr eh;struct stat st;
  if(fstat(fd,&st)<0||!S_ISREG(st.st_mode)||st.st_size<0||(uint64_t)st.st_size<sizeof eh||pread_full(fd,&eh,sizeof eh,0)<0)return 0;
  if(memcmp(eh.e_ident,ELFMAG,SELFMAG)||eh.e_ident[EI_CLASS]!=ELFCLASS64||eh.e_ident[EI_DATA]!=ELFDATA2LSB||eh.e_ident[EI_VERSION]!=EV_CURRENT||eh.e_version!=EV_CURRENT||eh.e_ehsize!=sizeof eh)return 0;
  if(eh.e_type!=ET_DYN)return 0;
#if defined(__aarch64__)
  if(eh.e_machine!=EM_AARCH64)return 0;
#elif defined(__x86_64__)
  if(eh.e_machine!=EM_X86_64)return 0;
#elif defined(__arm__)
  if(eh.e_machine!=EM_ARM)return 0;
#else
  return 0;
#endif
  uint64_t file_size=(uint64_t)st.st_size;
  if(!eh.e_phnum||eh.e_phnum>128||eh.e_phentsize!=sizeof(Elf64_Phdr)||eh.e_phoff<sizeof eh)return 0;
  uint64_t phdr_bytes=(uint64_t)eh.e_phnum*(uint64_t)sizeof(Elf64_Phdr);
  if(!file_range(eh.e_phoff,phdr_bytes,file_size))return 0;
  int saw_interp=0,saw_exec_entry=0;const char *expected=expected_interp();
  for(uint16_t i=0;i<eh.e_phnum;i++){
    Elf64_Phdr ph;uint64_t off=eh.e_phoff+(uint64_t)i*sizeof ph;
    if(pread_full(fd,&ph,sizeof ph,(off_t)off)<0)return 0;
    if(ph.p_type==PT_NULL)continue;
    if(!file_range(ph.p_offset,ph.p_filesz,file_size))return 0;
    if(ph.p_type==PT_LOAD){
      if(!ph.p_memsz||ph.p_filesz>ph.p_memsz||ph.p_memsz>UINT64_MAX-ph.p_vaddr)return 0;
      if((ph.p_flags&~(PF_R|PF_W|PF_X))||!(ph.p_flags&PF_R)||((ph.p_flags&(PF_W|PF_X))==(PF_W|PF_X)))return 0;
      if(ph.p_align>1&&((ph.p_align&(ph.p_align-1))||ph.p_vaddr%ph.p_align!=ph.p_offset%ph.p_align))return 0;
      if((ph.p_flags&PF_X)&&eh.e_entry>=ph.p_vaddr&&eh.e_entry-ph.p_vaddr<ph.p_filesz)saw_exec_entry=1;
    }
    if(ph.p_type==PT_INTERP){
      if(saw_interp++||!expected||ph.p_filesz<2||ph.p_filesz>PATH_MAX)return 0;
      char interp[PATH_MAX+1];if(pread_full(fd,interp,(size_t)ph.p_filesz,(off_t)ph.p_offset)<0)return 0;
      if(interp[ph.p_filesz-1]!='\0'||strlen(interp)!=(size_t)ph.p_filesz-1||strcmp(interp,expected))return 0;
    }
  }
  return saw_exec_entry;