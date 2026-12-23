/* no_trace_marker.so stops the graphics drivers from writing kernel trace markers for this process.
 *
 * By Stephen Moskal, from openmw-vr-steam-frame (GPL-3.0). The code is his; I only rewrote this comment.
 *
 * SteamOS builds Mesa with gpuvis support, and any user can write to the kernel's trace marker
 * (/sys/kernel/tracing/trace_marker). So Mesa formats a line of text and makes a write() call at the start
 * and end of every traced driver function, and there's one of those behind each OpenGL draw call. OpenMW
 * makes thousands of draw calls a frame. Mesa has no switch for it, but it gives up quietly when it can't
 * open that file. This library is loaded with LD_PRELOAD and makes that one open fail. Every other open
 * goes straight to the kernel, so an open() hook preloaded after this one won't see the game's files.
 *
 * scripts/build.sh builds it and the launcher from scripts/frame_setup.py loads it. Start the launcher
 * with OPENMW_FRAME_TRACE_MARKERS=1 to leave it out, for tracing the game with gpuvis.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <unistd.h>

#define EXPORT __attribute__((visibility("default")))

static int do_open(int dirfd, const char *path, int flags, mode_t mode)
{
    /* The file is refused by its name, wherever it is: the last part of the path, whole. */
    const char *name = path ? strrchr(path, '/') : NULL;
    name = name ? name + 1 : path;
    if (name && strcmp(name, "trace_marker") == 0) {
        errno = EACCES;
        return -1;
    }
    return (int)syscall(SYS_openat, dirfd, path, flags, mode);
}

/* The mode argument is only there when the flags ask for a file to be made. The test is glibc's own
 * (__OPEN_NEEDS_MODE): O_TMPFILE includes the O_DIRECTORY bit, so "any bit of it" would be wrong. */
#define MODE_FROM(last) \
    mode_t mode = 0; \
    if ((flags & O_CREAT) != 0 || (flags & __O_TMPFILE) == __O_TMPFILE) { \
        va_list ap; \
        va_start(ap, last); \
        mode = (mode_t)va_arg(ap, int); \
        va_end(ap); \
    }

EXPORT int open(const char *path, int flags, ...) { MODE_FROM(flags) return do_open(AT_FDCWD, path, flags, mode); }
EXPORT int open64(const char *path, int flags, ...) { MODE_FROM(flags) return do_open(AT_FDCWD, path, flags, mode); }
EXPORT int openat(int dirfd, const char *path, int flags, ...) { MODE_FROM(flags) return do_open(dirfd, path, flags, mode); }
EXPORT int openat64(int dirfd, const char *path, int flags, ...) { MODE_FROM(flags) return do_open(dirfd, path, flags, mode); }

/* What a fortified program calls when the compiler cannot see its flags. */
EXPORT int __open_2(const char *path, int flags) { return do_open(AT_FDCWD, path, flags, 0); }
EXPORT int __open64_2(const char *path, int flags) { return do_open(AT_FDCWD, path, flags, 0); }
EXPORT int __openat_2(int dirfd, const char *path, int flags) { return do_open(dirfd, path, flags, 0); }
EXPORT int __openat64_2(int dirfd, const char *path, int flags) { return do_open(dirfd, path, flags, 0); }
