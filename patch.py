# -*- coding: utf-8 -*-
"""Pigeon Agents 汉化补丁 —— 直接改写 pigeon.exe 内嵌的字符串字面量（非截图翻译）。

用法:
    python patch.py --game-dir "C:/Program Files (x86)/Steam/steamapps/common/Pigeon Agents/game"
    python patch.py --restore --game-dir "..."      # 还原
    python patch.py --dry-run                       # 只检查容量，不写文件

原理:
  * 游戏（Rust + 自研引擎）把界面文本以 UTF-8 字面量形式放在 .rdata 的字符串池中，
    代码用 (指针, 长度) 引用。中文 UTF-8 每字 3 字节，因此只要译文不比原文长，
    即可原地覆盖并在尾部用空格补齐，不必改动任何指针/长度，安全可靠。
  * 字体候选表里的 Tahoma/Segoe UI/Consolas 改为系统自带的 simhei.ttf，
    保证中文能正常渲染。
"""
import argparse, json, os, shutil, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TSV = os.path.join(HERE, "zh.tsv")
REFS_IDX = os.path.join(HERE, "refs_idx.json")
BACKUP_SUFFIX = ".orig_zh_bak"

# .rdata 中可能出现界面文案的区间（文件偏移）
RDATA_POOL_START = 0x2a30000
RDATA_POOL_END = 0x2d5f000

# .rdata 中一段全零的未用空间，用于存放放不下的译文（重定位）
CAVE_START = 0x2c19600
CAVE_END = 0x2c4e900

# 代码/数据地址换算：.text raw 0x400 rva 0x1000; .rdata raw 0x286d000 rva 0x286e000
TEXT_FILE_DELTA = 0xc00      # file_off = rva - 0xc00  (in .text)
DATA_FILE_DELTA = -0x1000    # file_off = rva - 0x1000 (in .rdata)
BASE = 0x140000000

FONT_TABLE_RANGE = (0x2a84d00, 0x2a85400)
FONT_CANDIDATES = [
    b"tahoma.ttf", b"Tahoma.ttf", b"tahomabd.ttf", b"TahomaBD.ttf", b"Tahoma Bold.ttf",
    b"segoeui.ttf", b"segoeuib.ttf", b"segoeuil.ttf", b"segoeuisl.ttf", b"Segoe UI.ttf",
    b"Segoe UI Bold.ttf", b"consola.ttf", b"Consolas.ttf", b"consolab.ttf",
    b"verdana.ttf", b"Verdana.ttf", b"arial.ttf", b"Arial.ttf", b"calibri.ttf",
]
FONT_NEW = b"simhei.ttf"

_md = None
_X = None
_refs_idx = None


def _get_cs():
    global _md, _X
    if _md is None:
        import capstone
        _md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        _md.detail = True
        _X = capstone.x86
    return _md, _X


def load_refs():
    global _refs_idx
    if _refs_idx is None:
        with open(REFS_IDX, "r") as f:
            _refs_idx = {int(k): v for k, v in json.load(f).items()}
    return _refs_idx


def _len_sites(data, lea_rva, lea_size, old_len):
    """在 lea 附近寻找长度常量，返回 imm 所在文件偏移列表。
    支持三种写法：
      1) mov r32, old_len                （寄存器传参）
      2) lea reg,[rip+X] 之后把 reg 存到 [rsp+A]，再把 old_len 存到 [rsp+B]
      3) lea 前一条 mov [rsp+A], old_len  （随后把长度作为实参压栈）
    """
    md, X = _get_cs()
    fo = lea_rva - TEXT_FILE_DELTA
    vaddr = BASE + lea_rva
    sites = []
    insns = list(md.disasm(data[fo:fo + lea_size + 96], vaddr))
    if not insns or insns[0].address != vaddr or insns[0].mnemonic != "lea":
        return []
    lea = insns[0]
    dst_reg = lea.operands[0].reg if lea.operands[0].type == X.X86_OP_REG else None
    slot = None
    steps = 0
    for ins in insns[1:]:
        steps += 1
        if steps > 14:
            break
        if ins.mnemonic in ("jmp", "ret", "call", "int3"):
            break
        if ins.mnemonic == "mov" and len(ins.operands) == 2:
            a, b = ins.operands
            if (slot is None and dst_reg is not None and a.type == X.X86_OP_MEM
                    and a.mem.base in (X.X86_REG_RSP, X.X86_REG_RBP)
                    and b.type == X.X86_OP_REG and b.reg == dst_reg):
                slot = a.mem.disp
            if (a.type == X.X86_OP_MEM and a.mem.base in (X.X86_REG_RSP, X.X86_REG_RBP)
                    and b.type == X.X86_OP_IMM and b.imm == old_len and ins.size >= 6):
                if (slot is not None and abs(a.mem.disp - slot) <= 0x60) or (slot is None and steps <= 4):
                    sites.append(ins.address - BASE - TEXT_FILE_DELTA + ins.size - 4)
            if (a.type == X.X86_OP_REG and b.type == X.X86_OP_IMM
                    and b.imm == old_len and ins.size >= 5):
                sites.append(ins.address - BASE - TEXT_FILE_DELTA + ins.size - 4)
    if sites:
        return sorted(set(sites))
    # backward: align decoding so that it ends exactly at the lea
    for back in range(3, 19):
        st = fo - back
        if st < 0x400:
            continue
        seq = []
        ok = False
        for ins in md.disasm(data[st:st + back + lea_size], BASE + lea_rva - back):
            if ins.address == vaddr:
                ok = True
                break
            seq.append(ins)
            if ins.address + ins.size > vaddr:
                break
        if not ok:
            continue
        found = None
        for idx, ins in enumerate(reversed(seq)):
            if ins.mnemonic in ("jmp", "ret", "call") or ins.mnemonic.startswith("j"):
                break
            if ins.mnemonic == "mov" and len(ins.operands) == 2:
                a, b = ins.operands
                if (a.type == X.X86_OP_REG and b.type == X.X86_OP_IMM
                        and b.imm == old_len and ins.size >= 5):
                    found = ins.address - BASE - TEXT_FILE_DELTA + ins.size - 4
                    break
                if (idx == 0 and a.type == X.X86_OP_MEM and a.mem.base in (X.X86_REG_RSP, X.X86_REG_RBP)
                        and b.type == X.X86_OP_IMM and b.imm == old_len and ins.size >= 6):
                    found = ins.address - BASE - TEXT_FILE_DELTA + ins.size - 4
                    break
        if found is not None:
            return [found]
    return sites


def load_tsv(path=None):
    import glob
    files = sorted(glob.glob(os.path.join(HERE, "tr", "*.tsv"))) or [TSV]
    rows = []
    for fn in files:
        rows += _load_one(fn)
    return rows


def _load_one(path):
    rows = []
    with open(path, "r", encoding="utf-8-sig") as f:
        for ln, line in enumerate(f, 1):
            line = line.rstrip("\n\r")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                print(f"[warn] {os.path.basename(path)}:{ln} 格式错误: {line[:60]!r}")
                continue
            en, zh = parts[0], parts[1]
            rows.append((ln, en, en.encode("utf-8"), zh, zh.encode("utf-8")))
    return rows


def find_occurrences(data, needle):
    """在 .rdata 的游戏文案池中查找 needle 的所有出现位置。"""
    out = []
    start = RDATA_POOL_START
    while True:
        i = data.find(needle, start, RDATA_POOL_END)
        if i < 0:
            break
        out.append(i)
        start = i + 1
    return out


def boundary_ok(data, off, n):
    """判断出现处是否像一个独立字面量（避免命中文中普通单词/API 名）。"""
    prev_b = data[off - 1] if off > 0 else 0
    next_b = data[off + n] if off + n < len(data) else 0
    if 48 <= prev_b <= 57 or prev_b == 95:
        return False
    if 97 <= next_b <= 122 or 48 <= next_b <= 57 or next_b == 95:
        return False
    if next_b == 32 and off + n + 1 < len(data) and 97 <= data[off + n + 1] <= 122:
        return False
    return True


def patch_strings(data, rows, refs_idx, cave):
    patched = []  # 已处理的原始字节区间
    stats = []
    for ln, en, en_b, zh, zh_b in sorted(rows, key=lambda r: -len(r[2])):
        if not en_b:
            continue
        force = en.startswith("!")
        if force:
            en = en[1:]
            en_b = en_b[1:]
        occs = find_occurrences(data, en_b)
        done = 0
        reloc = 0
        trusted_occ = 0
        for off in occs:
            end = off + len(en_b)
            if any(not (end <= a or off >= b) for a, b in patched):
                continue
            is_ref = (off - DATA_FILE_DELTA) in refs_idx or bool(pair_offsets(data, off, len(en_b)))
            if not (is_ref or force or boundary_ok(data, off, len(en_b))):
                continue
            trusted_occ += 1
            if len(zh_b) <= len(en_b):
                pad = len(en_b) - len(zh_b)
                data[off:end] = zh_b + b" " * pad
                done += 1
            else:
                if try_relocate(data, off, len(en_b), zh_b, cave, refs_idx):
                    reloc += 1
                else:
                    continue
            patched.append((off, end))
        if done or reloc:
            stats.append((en, zh, len(occs), done + reloc, ("重定位 %d 处" % reloc) if reloc else ""))
        elif len(zh_b) > len(en_b) and trusted_occ == 0:
            stats.append((en, zh, len(occs), 0, "未找到独立出现"))
        elif len(zh_b) > len(en_b):
            stats.append((en, zh, len(occs), 0, "过长(%d>%d)且无法重定位" % (len(zh_b), len(en_b))))
        else:
            stats.append((en, zh, len(occs), 0, "未找到独立出现"))
    return stats


def pair_offsets(data, off, en_len):
    """查找 .rdata 中指向该字面量的 (ptr u64, len u64) 表项。"""
    va = BASE + (off - DATA_FILE_DELTA)
    pat = struct.pack("<QQ", va, en_len)
    out = []
    s = RDATA_POOL_START
    while True:
        j = data.find(pat, s, RDATA_POOL_END)
        if j < 0:
            break
        out.append(j)
        s = j + 1
    return out


def try_relocate(data, off, en_len, zh_b, cave, refs_idx):
    """把放不下的译文写入空白区，并修补引用该字面量的位置：
       * 代码里的 lea r64,[rip+disp32] + 邻近的长度常量（寄存器 / 栈槽）
       * .rdata 里的 (ptr u64, len u64) 表项
    对无法确认长度写法的引用点保持原样（该路径继续显示英文），只修补能确认的。
    返回 True 表示成功。"""
    rva = off - DATA_FILE_DELTA
    va = BASE + rva
    leas = refs_idx.get(rva, [])
    plans = []
    for lea_rva, lea_size, mnem in leas:
        fo = lea_rva - TEXT_FILE_DELTA
        if fo < 0x400 or fo + 8 > len(data):
            continue
        b0 = data[fo:fo + 3]
        if not (b0[1] == 0x8d and (b0[2] & 0xC7) == 0x05):
            continue
        sites = _len_sites(data, lea_rva, lea_size, en_len)
        if not sites:
            continue
        plans.append(("lea", fo, sites[0]))
    for j in pair_offsets(data, off, en_len):
        plans.append(("pair", j, 0))
    if not plans:
        return False
    cur = cave[0]
    new_off = cur
    if new_off + len(zh_b) + 1 > CAVE_END:
        return False
    data[new_off:new_off + len(zh_b)] = zh_b
    data[new_off + len(zh_b)] = 0
    cave[0] = new_off + len(zh_b) + 1
    new_rva = new_off - DATA_FILE_DELTA
    new_va = BASE + new_rva
    for kind, p1, p2 in plans:
        if kind == "lea":
            lea_end_rva = (p1 + TEXT_FILE_DELTA) + 7
            struct.pack_into("<i", data, p1 + 3, new_rva - lea_end_rva)
            struct.pack_into("<I", data, p2, len(zh_b))
        else:
            struct.pack_into("<QQ", data, p1, new_va, len(zh_b))
    return True


def patch_font(data):
    """把字体候选表里的西文字体改成 simhei.ttf，返回替换个数。"""
    lo, hi = FONT_TABLE_RANGE
    n = 0
    for old in FONT_CANDIDATES:
        if len(old) < len(FONT_NEW):
            continue
        start = lo
        while True:
            j = data.find(old, start, hi)
            if j < 0:
                break
            rva = j - 0x286d000 + 0x286e000  # 该节 raw 0x286d000 / rva 0x286e000
            ptr = 0x140000000 + rva
            # 修正 (ptr,len) 表项的长度
            pat = struct.pack("<Q", ptr)
            k = lo
            while True:
                k = data.find(pat, k, hi)
                if k < 0:
                    break
                if struct.unpack_from("<Q", data, k + 8)[0] == len(old):
                    struct.pack_into("<Q", data, k + 8, len(FONT_NEW))
                k += 1
            data[j:j + len(old)] = FONT_NEW.ljust(len(old), b" ")
            n += 1
            start = j + len(old)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=None, help="游戏 game 目录（含 pigeon.exe）")
    ap.add_argument("--exe", default=None, help="直接指定 pigeon.exe 路径")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-font", action="store_true")
    ap.add_argument("--report", default=None)
    args = ap.parse_args()

    if args.exe:
        exe = args.exe
    else:
        if not args.game_dir:
            print("需要 --game-dir 或 --exe")
            sys.exit(2)
        exe = os.path.join(args.game_dir, "pigeon.exe")
    bak = exe + BACKUP_SUFFIX

    if args.restore:
        if os.path.exists(bak):
            shutil.copy2(bak, exe)
            print("已还原:", exe)
        else:
            print("未找到备份:", bak)
        return

    if not os.path.exists(exe):
        print("找不到:", exe)
        sys.exit(1)

    if not os.path.exists(bak):
        if not args.dry_run:
            shutil.copy2(exe, bak)
            print("已备份原文件 ->", bak)
    src = bak if os.path.exists(bak) else exe
    data = bytearray(open(src, "rb").read())
    orig = bytes(data)

    rows = load_tsv(TSV)
    if not os.path.exists(REFS_IDX):
        print("缺少 refs_idx.json，无法重定位过短词条")
        refs_idx = {}
    else:
        refs_idx = load_refs()
    cave = [CAVE_START]
    stats = patch_strings(data, rows, refs_idx, cave)

    ok = [s for s in stats if s[3] > 0]
    fail_len = [s for s in stats if s[4].startswith("译文过长")]
    fail_miss = [s for s in stats if s[4] and not s[4].startswith("译文过长")]
    total_occ = sum(s[3] for s in stats)
    print(f"词条 {len(stats)}: 生效 {len(ok)} 条 / 共替换 {total_occ} 处; 过长 {len(fail_len)}; 未找到 {len(fail_miss)}")

    font_n = 0
    if not args.no_font:
        font_n = patch_font(data)
    print("字体替换处数:", font_n)

    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            for en, zh, n, d, err in stats:
                f.write(f"{d}/{n}\t{err}\t{en}\t{zh}\n")
        print("报告:", args.report)

    if args.dry_run:
        print("dry-run: 未写入。")
        return

    if bytes(data) != orig:
        open(exe, "wb").write(data)
        print("已写入:", exe)
    else:
        print("无变化。")


if __name__ == "__main__":
    main()
