# Optional mksh Native ABI fixture

These configuration/generated headers belong only to the explicit mlibc mksh
regression build. `tools/packaging/fetch_test_source.py` fetches its pinned,
unmodified source into `build/cache/test-sources/mksh` on demand. Production
musl userland uses upstream BusyBox and does not fetch or build mksh.

The generated headers retain their original copyright and permission notices.
Review/regenerate them when updating the test revision.
