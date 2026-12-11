#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "run=\$(mktemp -d)" 0 "Create a run directory"
        rlRun "pushd data"
    rlPhaseEnd

    rlPhaseStartTest "Clean up ready guests"
        rlRun -s "tmt run --id $run/abc --before cleanup"
        rlRun -s "podman ps | grep tmt-abc"

        rlRun -s "tmt run --last cleanup"
        rlRun -s "podman ps -a | grep tmt-abc" 1
    rlPhaseEnd

    rlPhaseStartTest "Clean up a guest that became unavailable"
        rlRun -s "tmt run --id $run/def --before cleanup"
        rlRun -s "podman ps | grep tmt-def"

        # Stop a provisioned container so its guest is no longer ready.
        container=$(podman ps --filter name=tmt-def --format '{{.Names}}' | sort | head -n 1)
        rlRun "test -n '$container'"
        rlRun "podman stop '$container'"
        rlRun -s "podman inspect --format '{{.State.Running}}' '$container'"
        rlAssertGrep "false" "$rlRun_LOG"

        # A prepare script should run only on the guest tmt still considers ready.
        rlRun -s "tmt run -vvv --last prepare --again"
        rlAssertEquals "prepare runs only on the ready guest" \
            "1" "$(grep -c 'out: cleanup-test-prepare-marker' "$rlRun_LOG")"

        rlRun -s "tmt run --last cleanup"
        rlRun -s "podman ps -a | grep tmt-def" 1
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "popd"
        rlGetTestState || rlFileSubmit "$run/log.txt"
        rlRun "rm -r $run" 0 "Remove the run directory"
    rlPhaseEnd
rlJournalEnd
