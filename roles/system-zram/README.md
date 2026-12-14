# system-zram

Gives a host compressed swap held in memory (zram), with
`systemd-zram-generator`. It is for small hosts that would otherwise have no
swap and hang when memory runs out. Nothing is written to disk.

zram uses memory itself: pages in it take their compressed size.

A size or algorithm change applies without a reboot: the role stops the old
device (which turns its swap off and moves the swapped pages back into
memory), starts the new one, and asserts `/dev/zram0` is an active swap
device.

## Variables

| Variable | Default | Description |
|---|---|---|
| `system_zram_size` | `ram / 2` | Device size, as a `zram-generator` expression in MB |
| `system_zram_compression` | `zstd` | Compression algorithm |

## Verify

```bash
swapon --show   # lists /dev/zram0
zramctl         # size, algorithm and compressed use
```

## Remove

Delete `/etc/systemd/zram-generator.conf`, remove the
`systemd-zram-generator` package and reboot.
