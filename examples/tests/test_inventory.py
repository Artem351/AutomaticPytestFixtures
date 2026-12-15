"""Read-only inventory of a Linux guest or board."""


def test_inventory(shell, artifacts_dir):
    checks = [
        ("Kernel", "uname -sr"),
        ("Architecture", "uname -m"),
        ("Online CPU IDs", "cat /sys/devices/system/cpu/online"),
        ("RAM", "grep '^MemTotal:' /proc/meminfo"),
        ("Block devices", "ls -1 /sys/block"),
    ]
    with (artifacts_dir / "inventory.txt").open("w", encoding="utf-8") as output:
        for label, command in checks:
            result = shell.run(command)
            value = result.output.strip()
            print(f"{label}: {value}")
            output.write(f"{label}: {value}\n")
            result.check()
            assert value, f"No data for {label}"
