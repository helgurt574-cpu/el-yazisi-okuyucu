/* El Yazısı Okuyucu.app'in asıl programı: uygulamanın içindeki Python ile program/calistir.py'yi açar.
   Betik yerine derlenmiş program: macOS, Apple işlemcili Mac'te uygulamayı doğrudan (Rosetta istemeden) açar. */
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int main(void) {
    char yol[PATH_MAX], gercek[PATH_MAX], python[PATH_MAX], betik[PATH_MAX];
    uint32_t boy = sizeof yol;
    if (_NSGetExecutablePath(yol, &boy) != 0 || realpath(yol, gercek) == NULL)
        return 1;
    const char *macos = dirname(gercek); /* .../Contents/MacOS */
    snprintf(python, sizeof python, "%s/../Resources/python/bin/python3", macos);
    snprintf(betik, sizeof betik, "%s/../Resources/program/calistir.py", macos);
    char *const arg[] = {python, betik, NULL};
    execv(python, arg);
    perror(python);
    return 1;
}
