# Next release — 0.1.24 release candidate

[OrBeats 0.1.24](0.1.24.md) is prepared locally as a release candidate:
desktop 0.1.24, main plugin 0.8102, pipeline 0.5403-orb.21, web interface
0.7.40-orb.25 and Extras 0.0015.

It is **not published**. CI on the current head passed (1,938 passed,
122 skipped) and produced the unsigned Windows NSIS candidate. Pending: a
separate Linux AppImage build, final asset hashes, publication review, and an
interactive Windows install/upgrade/uninstall check.

Open decision: the in-app update check still reads upstream `Wkrotik/OrBeats`
(`release_updates.REPO`); fork releases are manual downloads until that feed
strategy changes.
