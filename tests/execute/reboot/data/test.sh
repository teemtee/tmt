#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "set -o pipefail"
    rlPhaseEnd

    rlPhaseStartTest "Check reboot variables"
        for variable in TMT_REBOOT_COUNT RSTRNT_REBOOTCOUNT REBOOTCOUNT; do
            rlLog "$variable=${!variable}"
            rlRun "[[ -n '${!variable}' ]]" 0 \
                "Reboot count variable '$variable' must be defined."
        done
    rlPhaseEnd

    if [ "${OUT_OF_BAND_REBOOT:-no}" = "yes" ]; then
        rlPhaseStartTest "Reboot the guest outside of tmt"
            rlLog "TMT_TEST_RESTART_COUNT=${TMT_TEST_RESTART_COUNT:-0}"

            if [ "${TMT_TEST_RESTART_COUNT:-0}" == "0" ]; then
                # Use an external reboot instead of tmt-reboot to exercise
                # reconnect after the guest disappears unexpectedly (#5164).
                # Stop sshd to make the SSH connection fail immediately. This
                # lets tmt exercise reconnect while the guest is rebooting.
                rlRun "systemctl stop sshd"
                rlRun "systemctl reboot"
                sleep 120
                rlFail "The guest did not reboot"
                exit 1
            fi

            rlLog "The guest rebooted externally and the test was restarted."
        rlPhaseEnd

    # Before
    elif [ "$TMT_REBOOT_COUNT" == "0" ]; then
        rlPhaseStartTest "Before reboot"
            rlRun "tmt-reboot" 0 "Reboot using 'tmt-reboot'."
            # Add sleep to check that the test is killed by tmt-reboot
            rlRun "sleep 3600"
        rlPhaseEnd

    # First
    elif [ "$TMT_REBOOT_COUNT" == "1" ]; then
        rlPhaseStartTest "After first reboot"
            rlRun "rstrnt-reboot" 0 "Reboot using 'rstrnt-reboot'."
        rlPhaseEnd

    # Second
    elif [ "$TMT_REBOOT_COUNT" == "2" ]; then
        rlPhaseStartTest "After second reboot"
            rlRun "rhts-reboot" 0 "Reboot using 'rhts-reboot'."
        rlPhaseEnd

    # Third
    elif [ "$TMT_REBOOT_COUNT" == "3" ]; then
        rlPhaseStartTest "After third reboot"
            rlLog "We're done!"
        rlPhaseEnd

    # Weird
    else
        rlPhaseStartTest "Weird"
            rlFail "Unexpected reboot count '$TMT_REBOOT_COUNT'."
        rlPhaseEnd
    fi
rlJournalEnd
