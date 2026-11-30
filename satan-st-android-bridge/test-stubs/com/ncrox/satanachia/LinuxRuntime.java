package com.ncrox.satanachia;
public final class LinuxRuntime {
    public static final class Launch {
        public final String exe, cwd; public final String[] args, env;
        public Launch(String exe,String cwd,String[] args,String[] env){this.exe=exe;this.cwd=cwd;this.args=args;this.env=env;}
    }
}
