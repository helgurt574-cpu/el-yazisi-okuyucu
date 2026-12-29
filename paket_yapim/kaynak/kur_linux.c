/* Linux "Kur" dosyası: çift tıklanınca kurulum penceresini açar.
 * Dosya yöneticileri (Ubuntu 24.04 Dosyalar) betikleri çift tıklamayla çalıştırmadığı için küçük bir programdır;
 * asıl işi yanındaki veri/kur.sh yapar. hazirla.sh derler (zig cc, statik). */
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(void) {
    char yol[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", yol, sizeof yol - 16);
    if (n <= 0) return 1;
    yol[n] = 0;
    char *bolu = strrchr(yol, '/');
    if (!bolu) return 1;
    strcpy(bolu + 1, "veri/kur.sh");
    execl("/bin/sh", "sh", yol, (char *)0);
    perror(yol);
    return 1;
}
