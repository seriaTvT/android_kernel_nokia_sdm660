/* SPDX-License-Identifier: GPL-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <linux/dm-ioctl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static void init_request(struct dm_ioctl *req, size_t size)
{
    memset(req, 0, size);
    req->version[0] = DM_VERSION_MAJOR;
    req->data_size = size;
    req->data_start = sizeof(*req);
    req->flags = DM_READONLY_FLAG;
    strcpy(req->name, "system");
}

static int check_verity(const char *part)
{
    _Alignas(struct dm_ioctl) unsigned char table[1024];
    struct dm_ioctl *req = (void *)table;
    struct dm_target_spec *target;
    char *args;
    int length, control, saved;
    const char *stage = "open";

    control = open("/dev/mapper/control", O_RDWR | O_CLOEXEC);
    if (control < 0)
        goto fail;
    stage = "create";
    init_request(req, sizeof(*req));
    if (ioctl(control, DM_DEV_CREATE, req) < 0)
        goto fail_close;

    stage = "table";
    init_request(req, sizeof(table));
    req->target_count = 1;
    target = (void *)(table + req->data_start);
    target->length = 1;
    strcpy(target->target_type, "android-verity");
    args = (char *)(target + 1);
    length = snprintf(args, sizeof(table) - (args - (char *)table), "/dev/%s", part);
    if (length < 0 || (size_t)length >= sizeof(table) - (args - (char *)table)) {
        errno = EINVAL;
        goto fail_close;
    }
    target->next = (sizeof(*target) + length + 1 + 7) & ~7U;
    if (ioctl(control, DM_TABLE_LOAD, req) < 0)
        goto fail_close;

    stage = "resume";
    init_request(req, sizeof(*req));
    if (ioctl(control, DM_DEV_SUSPEND, req) < 0)
        goto fail_close;

    close(control);
    puts("ok");
    return 0;

fail_close:
    saved = errno;
    close(control);
    errno = saved;
fail:
    printf("%s-errno-%d\n", stage, errno);
    return 1;
}

int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    return check_verity(argv[1]);
}
