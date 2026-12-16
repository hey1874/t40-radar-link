#!/bin/sh
# ---------------------------------------------------------------------------
# 40-hw-wdt.sh —— 硬件看门狗（Zynq cadence-wdt）的守护外壳
#
# 为什么要有外壳：hw_wdt.py 一旦退出，内核就把看门狗表停了（NOWAYOUT 没开），
# 保护等于没开。所以这里用 while 循环把它拉起来；只有它自己判"该退出保护"
# （rc=3，或存在 /root/hw_wdt.disarmed）时才停。
#
# 已启用 systemd 时跳过 autostart，flock 防重复启动：
#   1. /etc/systemd/system/t40-hwwdt.service   ← 开机就起，不依赖 start_all
#   2. /root/autostart/40-hw-wdt.sh           ← 无 systemd 时由 start_all 启动
# 之所以要两条：最常见的那种楔死就发生在 start_all 自己（insmod ath6kl）里，
# 那时 autostart 根本轮不到执行，只能靠 systemd 那条。
#
# 手动暂停判死：touch /root/hw_wdt.skip
# 彻底停用：    touch /root/hw_wdt.disarmed   （rm 掉后重新开机会自动恢复）
# 日志：        /root/hw_wdt.log
# ---------------------------------------------------------------------------
set -u
if [ "${1:-}" != service ] && systemctl -q is-enabled t40-hwwdt.service 2>/dev/null; then
    exit 0
fi
exec 9>/run/t40-hwwdt.lock
flock -n 9 || exit 0

MARK=/root/hw_wdt.disarmed
LOG=/root/hw_wdt.log

say() { echo "[$(date '+%m-%d %H:%M:%S')] [wrapper] $*" >> "$LOG"; }

if [ -e "$MARK" ]; then
    say "存在 $MARK，硬件看门狗不启用（rm 掉它可恢复）"
    exit 0
fi

say "启动 hw_wdt.py"
while :; do
    python3 -u /root/hw_wdt.py
    rc=$?
    say "hw_wdt.py 退出 rc=$rc"
    [ "$rc" = "3" ] && { say "它自己决定退出保护，不再拉起"; exit 0; }
    [ -e "$MARK" ] && { say "存在 $MARK，不再拉起"; exit 0; }
    sleep 2
done
