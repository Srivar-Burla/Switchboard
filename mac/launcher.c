/* Switchboard.app launcher. macOS 26+ won't open a bundle whose executable is a
 * shell script, so this tiny native program runs Switchboard's own Python:
 *   <folder>/.venv/bin/python <folder>/app/sb.py app
 * <folder> is the folder the .app sits in if it holds .venv, else ~/Applications/Switchboard. */
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int has_python(const char *dir) {
    char p[4096]; struct stat st;
    snprintf(p, sizeof p, "%s/.venv/bin/python", dir);
    return stat(p, &st) == 0 && (st.st_mode & S_IXUSR);
}

int main(int argc, char **argv) {
    char exe[4096], dir[4096];
    uint32_t size = sizeof exe;
    dir[0] = '\0';
    if (_NSGetExecutablePath(exe, &size) == 0 && realpath(exe, dir)) {
        for (int i = 0; i < 4; i++) { char *s = strrchr(dir, '/'); if (s) *s = '\0'; }
    }
    if (!dir[0] || !has_python(dir)) {
        const char *home = getenv("HOME");
        snprintf(dir, sizeof dir, "%s/Applications/Switchboard", home ? home : "");
    }
    if (!has_python(dir)) {
        system("osascript -e 'display alert \"Switchboard\" message \"Switchboard isn'\\''t installed in ~/Applications/Switchboard. Run the installer again.\" as critical'");
        return 1;
    }
    char python[4096], script[4096], log[4096];
    snprintf(python, sizeof python, "%s/.venv/bin/python", dir);
    snprintf(script, sizeof script, "%s/app/sb.py", dir);
    const char *home = getenv("HOME");
    if (home) {
        snprintf(log, sizeof log, "%s/Library/Logs/Switchboard.log", home);
        freopen(log, "a", stdout);
        freopen(log, "a", stderr);
    }
    if (chdir(dir) != 0) return 1;
    char *args[] = { python, script, "app", NULL };
    (void)argc; (void)argv;
    execv(python, args);
    perror("Switchboard: execv");
    return 1;
}
