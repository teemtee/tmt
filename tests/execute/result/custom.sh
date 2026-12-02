#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "pushd custom"
        rlRun "set -o pipefail"
        rlRun "run=\$(mktemp -d)" 0 "Creating run directory/id"
    rlPhaseEnd

    tmt_command="tmt run --scratch -a --id ${run} provision --how local execute -vv report -vv test --name"

    testName="/test/custom-results"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 1 "Test provides 'results.yaml' file by itself"
        rlAssertGrep "warn: Result format violation: 3.name - 'without-leading-slash' does not match '^/.*'" $rlRun_LOG
        rlAssertNotGrep "Result format violation: .*(start|end)-time" "$rlRun_LOG" -E
        rlAssertGrep "00:11:22 pass /test/custom-results/test/passing" $rlRun_LOG
        rlAssertGrep "pass passing subresult (subresult)" $rlRun_LOG
        rlAssertGrep "00:22:33 fail /test/custom-results/test/failing" $rlRun_LOG
        rlAssertGrep "00:00:00 skip /test/custom-results/test/skipped" $rlRun_LOG
        # The duration of the main result is replaced with the duration measured by tmt for the whole test.
        rlAssertGrep "00:00:00 pass /test/custom-results (on default-0) \[1/1\]" $rlRun_LOG
        rlAssertGrep "00:55:44 pass /test/custom-results/without-leading-slash" $rlRun_LOG
        rlAssertGrep "Note: custom test result name should start with '/'" $rlRun_LOG
        rlAssertGrep "total: 3 tests passed, 1 test failed and 1 test skipped" $rlRun_LOG

        rlAssertExists "$(sed -n 's/ *pass_log (\(.\+\))/\1/p' $rlRun_LOG)"
        rlAssertExists "$(sed -n 's/ *pass_subresult_log (\(.\+\))/\1/p' $rlRun_LOG)"
        rlAssertExists "$(sed -n 's/ *fail_log (\(.\+\))/\1/p' $rlRun_LOG)"
        rlAssertExists "$(sed -n 's/ *another_log (\(.\+\))/\1/p' $rlRun_LOG)"
        rlAssertExists "$(sed -n 's/ *slash_log (\(.\+\))/\1/p' $rlRun_LOG)"

        rlRun -s "yq -e '.[] | \"\\(.name) \\(.serial-number) \\(.result) \\(.guest.name)\"' $run/default/plan/execute/results.yaml"
        rlAssertGrep "/test/custom-results/test/passing 1 pass default-0" $rlRun_LOG
        rlAssertGrep "/test/custom-results/test/failing 1 fail default-0" $rlRun_LOG
        rlAssertGrep "/test/custom-results 1 pass default-0" $rlRun_LOG
        rlAssertGrep "/test/custom-results/without-leading-slash 1 pass default-0" $rlRun_LOG

        # tmt replaces the root result's timestamps with its own measurements.
        rlRun -s "yq -r -e '.[] | .name + \" \" + .[\"start-time\"] + \" \" + .[\"end-time\"]' \"$run/default/plan/execute/results.yaml\""
        rlAssertGrep "/test/custom-results/test/passing 2024-08-15T13:15:06.123456+00:00 2024-08-15T13:15:17.100000+00:00" "$rlRun_LOG" "-Fqx"
        rlAssertGrep "/test/custom-results/test/failing 2024-08-15T13:15:06+02:00 2024-08-15T06:15:29-05:00" "$rlRun_LOG" "-Fqx"
        rlAssertGrep "/test/custom-results/without-leading-slash 2024-08-15T13:15:06+00:00 2024-08-15T13:15:40+00:00" "$rlRun_LOG" "-Fqx"
        rlAssertGrep "/test/custom-results/test/skipped 2024-08-15T13:15:06+00:00 2024-08-15T13:15:06+00:00" "$rlRun_LOG" "-Fqx"
    rlPhaseEnd

    testName="/test/custom-json-results"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 1 "Test provides 'results.json' file by itself"
        rlAssertNotGrep "Result format violation" "$rlRun_LOG"
        rlAssertGrep "00:12:23 pass /test/custom-json-results/test/passing" $rlRun_LOG
        rlAssertGrep "00:23:34 fail /test/custom-json-results/test/failing" $rlRun_LOG
        # The duration of the main result is replaced with the duration measured by tmt for the whole test.
        rlAssertGrep "00:00:00 pass /test/custom-json-results .* \[1/1\]" $rlRun_LOG
        rlAssertGrep "total: 2 tests passed and 1 test failed" $rlRun_LOG

        rlAssertExists "$(sed -n 's/ *pass_log (\(.\+\))/\1/p' $rlRun_LOG)"
        rlAssertExists "$(sed -n 's/ *fail_log (\(.\+\))/\1/p' $rlRun_LOG)"
        rlAssertExists "$(sed -n 's/ *another_log (\(.\+\))/\1/p' $rlRun_LOG)"

        rlRun -s "yq -r -e '.[] | .name + \" \" + .[\"start-time\"] + \" \" + .[\"end-time\"]' \"$run/default/plan/execute/results.yaml\""
        rlAssertGrep "/test/custom-json-results/test/passing 2024-08-15T13:15:06.123456+00:00 2024-08-15T13:15:17.123456+00:00" "$rlRun_LOG" "-Fqx"
        rlAssertGrep "/test/custom-json-results/test/failing 2024-08-15T13:15:06+02:00 2024-08-15T13:15:29+02:00" "$rlRun_LOG" "-Fqx"
    rlPhaseEnd

    testName="/test/missing-custom-results"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test does not provide 'results.yaml' file"
        rlAssertGrep "custom results file not found in '/tmp/.*/default/plan/execute/data/guest/default-0/test/missing-custom-results-1/data" $rlRun_LOG
        rlAssertGrep "data/guest/default-0/test/missing-custom-results-1/output.txt" ${run}/default/plan/execute/results.yaml
    rlPhaseEnd

    testName="/test/empty-custom-results-file"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides empty 'results.yaml' file"
        rlAssertGrep "no custom results were provided" $rlRun_LOG
    rlPhaseEnd

    testName="/test/empty-custom-results-json"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides empty 'results.json' file"
        rlAssertGrep "no custom results were provided" $rlRun_LOG
    rlPhaseEnd

    testName="/test/wrong-yaml-results-file"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides 'results.yaml' in valid YAML but wrong results format"
        rlAssertGrep "Expected list in YAML data, got 'dict'." $rlRun_LOG
    rlPhaseEnd

    testName="/test/wrong-json-results-file"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides 'results.json' in valid JSON but wrong results format"
        rlAssertGrep "Expected list in JSON data, got 'dict'." $rlRun_LOG
    rlPhaseEnd

    testName="/test/invalid-yaml-results-file"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides 'results.yaml' not in YAML format"
        rlAssertGrep "Invalid YAML syntax." $rlRun_LOG
    rlPhaseEnd

    testName="/test/invalid-json-results-file"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides 'results.json' not in JSON format"
        rlAssertGrep "Invalid JSON syntax." $rlRun_LOG
    rlPhaseEnd

    testName="/test/wrong-yaml-content"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides partial result with wrong value"
        rlAssertGrep "Invalid partial custom result 'errrrrr'." $rlRun_LOG
        rlAssertGrep "warn: Result format violation: 0.result - 'errrrrr' is not one of \\['pass', 'fail', 'info', 'warn', 'error', 'skip', 'pending'\\]" $rlRun_LOG
    rlPhaseEnd

    testName="/test/unquoted-yaml-timestamp"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 0 "Test provides partial result with unquoted YAML timestamps"
        rlAssertGrep "warn: Result format violation: 0.start-time - datetime.datetime.* is not of type 'string'" "$rlRun_LOG"
        rlRun -s "yq -r -e '.[] | .name + \" \" + .[\"start-time\"] + \" \" + .[\"end-time\"]' \"$run/default/plan/execute/results.yaml\""
        rlAssertGrep "/test/unquoted-yaml-timestamp/test/unquoted 2024-08-15T13:15:06.123456+00:00 2024-08-15T13:15:40+00:00" "$rlRun_LOG" "-Fqx"
    rlPhaseEnd

    testName="/test/wrong-yaml-timestamp"
    rlPhaseStartTest "${testName}"
        rlRun -s "${tmt_command} ${testName} 2>&1 >/dev/null" 2 "Test provides partial results with date-only timestamps"
        rlAssertGrep "warn: Result format violation: 0.start-time - datetime.date(2024, 8, 15) is not of type 'string'" "$rlRun_LOG" "-F"
        rlAssertGrep "warn: Result format violation: 1.start-time - '2024-08-15' does not match" "$rlRun_LOG"
        rlAssertGrep "Malformed timestamp '2024-08-15'." "$rlRun_LOG" "-F"
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "rm -r ${run}" 0 "Remove run directory"
        rlRun "popd"
    rlPhaseEnd
rlJournalEnd
