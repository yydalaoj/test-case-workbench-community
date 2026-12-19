"""Collect a single active run's public artifacts. Never starts or retries a model."""
import argparse
import fcntl
import time
from pathlib import Path
from baseline import read, write, sha
from report import ledger, packet, report


def active(root):
    with (root/"lock").open("r") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def collect(root, dest):
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    archive = dest/"记录"
    archive.mkdir(exist_ok=True)
    manifest = read(root/"manifest.json")
    if (archive/"manifest.json").exists() and read(archive/"manifest.json") != manifest:
        raise ValueError("拒绝混入另一实验")
    write(archive/"manifest.json",manifest)
    rows = ledger(root)
    for r in rows:
        name = f'{r["index"]:02}'
        folder = archive/name
        folder.mkdir(exist_ok=True)
        if "resultHash" in r:
            target = folder/"result.json"
            if not target.exists():
                write(target,read(root/name/"result.json"))
            if sha(target.read_bytes()) != r["resultHash"]:
                raise ValueError("归档结果与原文不符")
        write(folder/"record.json",r)
    pending = active(root)
    title = "执行中" if pending else "试跑结束，待盲评" if len(rows)==30 else "已停止，请核查停止条件"
    tmp = dest/"进度.tmp"
    tmp.write_text("**"+title+"** · [协议与限制](评测说明.md) · [冻结清单](记录/manifest.json)\n\n"+report(rows,{}))
    tmp.replace(dest/"试跑进度.md")
    if not pending and rows and not any(r["status"]=="running" for r in rows):
        out = dest/("盲评-%02d" % len(rows))
        if not out.exists():
            packet(archive,rows,out,dest/"裁判/判据.json")
    return pending


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("dest",type=Path)
    p.add_argument("--follow",action="store_true")
    opts = p.parse_args()
    while collect(opts.root,opts.dest) and opts.follow:
        time.sleep(10)
