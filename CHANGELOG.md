# Changelog

## 0.1.1 · 2026-12-08

Fixes to [0.1.0](https://github.com/saberhq/human-in-the-way/releases/tag/v0.1.0), which lists what the kit holds. A
project set up with 0.1.0 needs nothing new.

- The dashboard reads a session's record again from its start when the file was replaced under the same name, inode
  and size, as Linux can do.
- A request to the dashboard with no HTTP version is refused the same way on every Python.
- A path the system fails to look up mid-change is answered as missing, never as an error.
- The checks pass on Linux and macOS, on Python 3.9 and the newest.
- The README opens with the kit's wordmark and names its author.
