# system-zram

Gives a host compressed swap held in memory (zram), with
`systemd-zram-generator`. It is for small hosts that would otherwise have no
swap and hang when memory runs out. Nothing is written to disk.

zram uses memory itself: pages in it take their compressed size.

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
