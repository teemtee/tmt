#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "set -o pipefail"
        rlRun "pushd data"

        run_tmt="tmt --feeling-safe run -avvv"
    rlPhaseEnd

    rlPhaseStartTest "Environment option overrides CLI"
        rlRun -s "TMT_PLUGIN_DISCOVER_FMF_TEST=env $run_tmt discover -h fmf --test cli"
        rlAssertGrep "/test/env" "$rlRun_LOG"
        rlAssertNotGrep "/test/cli" "$rlRun_LOG"
        rlAssertNotGrep "/test/fmf" "$rlRun_LOG"
    rlPhaseEnd

    rlPhaseStartTest "CLI option overrides FMF"
        rlRun -s "$run_tmt discover -h fmf --test cli"
        rlAssertGrep "/test/cli" "$rlRun_LOG"
        rlAssertNotGrep "/test/env" "$rlRun_LOG"
        rlAssertNotGrep "/test/fmf" "$rlRun_LOG"
    rlPhaseEnd

    rlPhaseStartTest "FMF option is used by default"
        rlRun -s "$run_tmt"
        rlAssertGrep "/test/fmf" "$rlRun_LOG"
        rlAssertNotGrep "/test/env" "$rlRun_LOG"
        rlAssertNotGrep "/test/cli" "$rlRun_LOG"
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "popd"
    rlPhaseEnd
rlJournalEnd
