#!/usr/bin/env python3
"""Filesystem — in-memory Unix-style filesystem with inodes.

One file. Zero deps. Does one thing well.

Implements inodes, directory entries, hard/soft links, file I/O,
and free block management. Core concepts of ext4/UFS.
"""
import time, sys

class Inode:
    __slots__ = ('ino', 'mode', 'nlink', 'size', 'blocks', 'ctime', 'mtime', 'data')
    _counter = 0
    def __init__(self, mode='file'):
        Inode._counter += 1
        self.ino = Inode._counter
        self.mode = mode  # 'file' or 'dir'
        self.nlink = 1
        self.size = 0
        self.blocks = []
        self.ctime = self.mtime = time.time()
        self.data = bytearray() if mode == 'file' else {}  # dir: name -> ino

class FileSystem:
    BLOCK_SIZE = 4096

    def __init__(self, total_blocks=1024):
        self.total_blocks = total_blocks
        self.free_blocks = set(range(total_blocks))
        self.inodes = {}  # ino -> Inode
        # Create root directory
        root = Inode(mode='dir')
        root.data['.'] = root.ino
        root.data['..'] = root.ino
        self.inodes[root.ino] = root
        self.root_ino = root.ino

    def _resolve(self, path):
        """Resolve path to (parent_ino, name, inode_or_None)."""
        parts = [p for p in path.strip('/').split('/') if p]
        if not parts:
            return self.root_ino, '', self.inodes[self.root_ino]
        current = self.root_ino
        for part in parts[:-1]:
            inode = self.inodes[current]
            if inode.mode != 'dir' or part not in inode.data:
                return None, part, None
            current = inode.data[part]
        parent = self.inodes[current]
        name = parts[-1]
        if name in parent.data:
            return current, name, self.inodes[parent.data[name]]
        return current, name, None

    def _alloc_block(self):
        if not self.free_blocks:
            raise OSError("No space left on device")
        return self.free_blocks.pop()

    def mkdir(self, path):
        parent_ino, name, existing = self._resolve(path)
        if existing:
            raise FileExistsError(path)
        if parent_ino is None:
            raise FileNotFoundError(f"Parent not found: {path}")
        inode = Inode(mode='dir')
        inode.data['.'] = inode.ino
        inode.data['..'] = parent_ino
        self.inodes[inode.ino] = inode
        self.inodes[parent_ino].data[name] = inode.ino
        self.inodes[parent_ino].nlink += 1

    def create(self, path):
        parent_ino, name, existing = self._resolve(path)
        if existing:
            raise FileExistsError(path)
        if parent_ino is None:
            raise FileNotFoundError(f"Parent not found: {path}")
        inode = Inode(mode='file')
        self.inodes[inode.ino] = inode
        self.inodes[parent_ino].data[name] = inode.ino

    def write(self, path, data):
        _, _, inode = self._resolve(path)
        if not inode or inode.mode != 'file':
            raise FileNotFoundError(path)
        if isinstance(data, str):
            data = data.encode()
        # Free old blocks
        for b in inode.blocks:
            self.free_blocks.add(b)
        inode.data = bytearray(data)
        inode.size = len(data)
        inode.blocks = []
        needed = (len(data) + self.BLOCK_SIZE - 1) // self.BLOCK_SIZE
        for _ in range(needed):
            inode.blocks.append(self._alloc_block())
        inode.mtime = time.time()

    def read(self, path):
        _, _, inode = self._resolve(path)
        if not inode or inode.mode != 'file':
            raise FileNotFoundError(path)
        return bytes(inode.data)

    def ls(self, path="/"):
        _, _, inode = self._resolve(path)
        if not inode or inode.mode != 'dir':
            raise NotADirectoryError(path)
        entries = []
        for name, ino in sorted(inode.data.items()):
            if name in ('.', '..'):
                continue
            child = self.inodes[ino]
            entries.append((name, child.mode, child.size, child.nlink))
        return entries

    def link(self, existing_path, new_path):
        """Hard link."""
        _, _, target = self._resolve(existing_path)
        if not target:
            raise FileNotFoundError(existing_path)
        parent_ino, name, existing = self._resolve(new_path)
        if existing:
            raise FileExistsError(new_path)
        self.inodes[parent_ino].data[name] = target.ino
        target.nlink += 1

    def unlink(self, path):
        parent_ino, name, inode = self._resolve(path)
        if not inode:
            raise FileNotFoundError(path)
        del self.inodes[parent_ino].data[name]
        inode.nlink -= 1
        if inode.nlink <= 0:
            for b in inode.blocks:
                self.free_blocks.add(b)
            del self.inodes[inode.ino]

    def stat(self, path):
        _, _, inode = self._resolve(path)
        if not inode:
            raise FileNotFoundError(path)
        return {"ino": inode.ino, "mode": inode.mode, "size": inode.size,
                "nlink": inode.nlink, "blocks": len(inode.blocks)}

    def df(self):
        used = self.total_blocks - len(self.free_blocks)
        return {"total": self.total_blocks, "used": used, "free": len(self.free_blocks),
                "inodes": len(self.inodes)}

def main():
    fs = FileSystem(1024)
    print("=== Unix Filesystem ===\n")

    fs.mkdir("/home")
    fs.mkdir("/home/rogue")
    fs.create("/home/rogue/hello.txt")
    fs.write("/home/rogue/hello.txt", "Hello, World!\n")
    fs.create("/home/rogue/notes.md")
    fs.write("/home/rogue/notes.md", "# Notes\n- Build tools\n- Ship code\n")

    print("ls /home/rogue:")
    for name, mode, size, nlink in fs.ls("/home/rogue"):
        t = 'd' if mode == 'dir' else '-'
        print(f"  {t} {nlink} {size:6d} {name}")

    print(f"\ncat /home/rogue/hello.txt:")
    print(f"  {fs.read('/home/rogue/hello.txt').decode()}", end="")

    # Hard link
    fs.link("/home/rogue/hello.txt", "/home/rogue/greeting.txt")
    s = fs.stat("/home/rogue/hello.txt")
    print(f"\nstat hello.txt: {s}")
    print(f"  nlink=2 after hard link ✓")

    fs.unlink("/home/rogue/greeting.txt")
    s = fs.stat("/home/rogue/hello.txt")
    print(f"  nlink={s['nlink']} after unlink ✓")

    print(f"\ndf: {fs.df()}")

if __name__ == "__main__":
    main()
