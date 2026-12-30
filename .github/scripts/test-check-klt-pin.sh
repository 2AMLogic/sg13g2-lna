#!/usr/bin/env bash
# Self-test for check-klt-pin.sh: prove the pin gate can fail (issue #294).
# Every case runs the gate with --root on a throwaway fixture tree built in
# a mktemp -d (never the checkout). The fixture carries two pins that differ
# (issue #310): a signoff pin and a layout pin, each with its home, the sites
# that restate it and the evidence that depends on it.
# Cases:
#   1. consistent tree with differing pins                     -> passes
#   2. KLT_RELEASE skew between run_flow.sh and run_native_drc.py -> FAILS
#   3. KLAYOUT_PIN skew between the same two files               -> FAILS
#   4. pin missing from run_native_drc.py (each pin)             -> FAILS
#   5. pin missing from run_flow.sh (each pin)                   -> FAILS
#   6. KLT_RELEASE and KLAYOUT_PIN skewed in one run -> FAILS with both
#      messages (the gate reports every skew, not just the first)
#   7. signoff-site drift: signoff/README.md names another release -> FAILS
#      against the signoff pin, not the layout pin
#   8. pin quoted differently (single quotes)         -> FAILS (fail closed)
#   9. README.md signoff-line drift (issue #320)                  -> FAILS
#  10. klayout== drift in layout/README.md prose (issue #320)     -> FAILS
#  11. historical dev-build string (0.9.2.dev1022+g…) in
#      layout/README.md prose leaves the gate green               -> passes
#  12. both README pins drifted in one run -> FAILS with both
#      messages (the gate reports every skew, not just the first)
#  13. docstring klayout-tools== drift in run_native_drc.py       -> FAILS
#      (issue #339). Every fixture's run_native_drc.py also carries the
#      f-string (klayout-tools=={KLT_RELEASE}); it holds no literal
#      version, so case 1 staying green proves it registers no pin.
#  14. signoff README line-8 "Consumes" prose pin drift            -> FAILS
#      (issue #341), with the pip-install line left correct
#  15. README reproduction-index comment pin drift (issue #341)    -> FAILS,
#      with the uvx line left correct
#  16. layout-site drift: layout/README.md names another release  -> FAILS
#      against the layout pin, not the signoff pin
#  17. README.md layout-line names the signoff release            -> FAILS
#      (the two pins are classified by role, not pooled)
#  18. README.md stops naming one of the pins                     -> FAILS
#  19. check-signoff.sh pin drift                                -> FAILS
#  20. signoff.yml's own installs skew from each other            -> FAILS
#  21. layout pin moved without re-minting the layout evidence
#      (klt_version.json still records the old release)           -> FAILS
#      (the issue #100 skew in its two-pin form)
#  22. signoff pin moved without re-attesting item 9 (item9.json
#      tools.klt left behind)                                    -> FAILS
#  23. layout pin moved everywhere it is read, evidence included -> passes
#  24. partial regeneration: klt_version.json re-minted but one report still
#      records the old release (each governed report)            -> FAILS
#  25. a governed report missing                                 -> FAILS
#  26. item 9's klt value outside pins.tools, or compact JSON    -> FAILS / passes
#  27. truncated or internally inconsistent layout version record -> FAILS
#  28. a runset runner's KLT_RELEASE, its report and its README.md prose
#      disagreeing, or either of the first and last missing       -> FAILS
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
CHECKER="$HERE/check-klt-pin.sh"
[ -f "$CHECKER" ] || { echo "FAIL: $CHECKER missing" >&2; exit 1; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
S=0.10.14
L=0.9.2
KLAY=0.30.12
R=0.10.10 # run_lvs_runset.sh's own pin
C=0.10.15 # run_lvs_committed.sh's own pin
REPORTS="drc_report extract_report lvs_report lvs_full_report erc_report native_drc_report"

mkroot() { # mkroot <name> [klt-in-runner] [klayout-in-runner] [klayout-in-flow]
  d="$TMP/$1"; klt_r="${2:-$L}"; klay_r="${3:-$KLAY}"; klay_f="${4:-$KLAY}"
  mkdir -p "$d/layout/lna_core" "$d/.github/workflows" "$d/.github/scripts" "$d/signoff/attest"
  printf 'KLT_RELEASE="%s"\nKLAYOUT_PIN="%s"\n' "$L" "$klay_f" > "$d/layout/run_flow.sh"
  {
    printf 'KLT_RELEASE = "%s"  # keep in sync with layout/run_flow.sh\n' "$klt_r"
    printf 'KLAYOUT_PIN = "%s"\n' "$klay_r"
    # issue #339: the docstring restates the pin in prose (stating the flow
    # pin, like the real file), and the f-string carries no literal
    # version — neither may skew the gate on its own.
    printf '  - klt: the pinned PyPI release klayout-tools==%s run isolated through\n' "$L"
    printf '        "KLT", f"uvx --isolated --from klayout-tools=={KLT_RELEASE} "\n'
  } > "$d/layout/run_native_drc.py"
  # the committed layout evidence records the release that minted it
  cat > "$d/layout/lna_core/klt_version.json" <<EOF
{
  "version": "$L",
  "package_version": "$L",
  "git_tag": "v$L",
  "is_release": true,
  "reinstall_spec": "klayout-tools==$L",
  "klayout_version": "$klay_f"
}
EOF
  for r in $REPORTS; do
    printf '{"provenance": {"klt_version": "%s"}}\n' "$L" > "$d/layout/lna_core/$r.json"
  done
  local pair n v
  for pair in "runset $R" "committed $C"; do
    read -r n v <<< "$pair"
    printf 'KLT_RELEASE="%s"\n' "$v" > "$d/layout/run_lvs_$n.sh"
    printf '{"provenance": {"klt_version": "%s"}}\n' "$v" > "$d/layout/lna_core/lvs_${n}_report.json"
  done
  printf 'python3 -m pip install "klayout-tools==%s"\n' "$S" > "$d/.github/scripts/check-signoff.sh"
  # two installs, like the real workflow's attest and signoff jobs
  printf 'run: python3 -m pip install "klayout-tools==%s"\nrun: python3 -m pip install "klayout-tools==%s"\n' "$S" "$S" \
    > "$d/.github/workflows/signoff.yml"
  printf 'python3 -m pip install "klayout-tools==%s"\n' "$S" > "$d/signoff/README.md"
  # issue #341: the signoff README's "Consumes" prose and the top-level
  # README's reproduction-index comment restate the pin in the same
  # klayout-tools== form the gate greps — represent both shapes.
  printf -- '- **Consumes**: `klt signoff` (klayout-tools, pinned `klayout-tools==%s` from\n  PyPI)\n' "$S" >> "$d/signoff/README.md"
  printf '{\n  "pins": {\n    "tools": {\n      "klt": "%s",\n      "ngspice": "46"\n    }\n  }\n}\n' "$S" \
    > "$d/signoff/attest/item9.json"
  {
    printf '| klayout-tools (`klt`), signoff | `klayout-tools==%s` | `.github/workflows/signoff.yml`, `signoff/README.md` |\n' "$S"
    printf '| klayout-tools (`klt`), layout evidence | `uvx --isolated --from klayout-tools==%s --with klayout==%s klt` | `layout/run_flow.sh` (`KLT_RELEASE`) |\n' "$L" "$klay_f"
    printf '[s](layout/run_lvs_runset.sh) produces with klt %s, [c](layout/run_lvs_committed.sh) produces with klt %s\n' "$R" "$C"
    printf '.github/scripts/check-signoff.sh       # T1 verdict of record is current (needs klayout-tools==%s)\n' "$S"
  } > "$d/README.md"
  {
    printf 'python3 -m venv .venv && .venv/bin/pip install klayout==%s\n' "$klay_f"
    printf '`run_flow.sh` runs klt as the **PyPI release** `klayout-tools==%s`,\n' "$L"
  } > "$d/layout/README.md"
}
run() { # run <label> <want 0|1> <name> [required-output-substring]
  label="$1"; want="$2"; d="$TMP/$3"; pat="${4:-}"
  if out="$(bash "$CHECKER" --root "$d" 2>&1)"; then got=0; else got=1; fi
  if [ "$got" -ne "$want" ]; then
    echo "FAIL: $label (exit-class $got, wanted $want)"; printf '%s\n' "$out" | sed 's/^/    /'; fail=$((fail+1)); return
  fi
  if [ -n "$pat" ] && ! printf '%s\n' "$out" | grep -qF -- "$pat"; then
    echo "FAIL: $label (exited $want but output lacks: $pat)"; printf '%s\n' "$out" | sed 's/^/    /'; fail=$((fail+1)); return
  fi
  echo "PASS: $label"; pass=$((pass+1))
}

mkroot ok
run "differing signoff and layout pins pass when each is consistent" 0 ok \
  "ok: klt pins are consistent (signoff $S, layout $L)"

mkroot klt_skew "0.8.0"
run "KLT_RELEASE skew between the two sites" 1 klt_skew \
  "layout/run_native_drc.py pins '0.8.0', layout/run_flow.sh KLT_RELEASE is $L"

mkroot klay_skew "" "0.29.0"
run "KLAYOUT_PIN skew between the two sites" 1 klay_skew \
  "layout/run_native_drc.py pins KLayout '0.29.0', layout/run_flow.sh KLAYOUT_PIN is $KLAY"

mkroot m_klt_runner; sed -i '/^KLT_RELEASE = /d' "$TMP/m_klt_runner/layout/run_native_drc.py"
run "KLT_RELEASE missing from run_native_drc.py" 1 m_klt_runner "no KLT_RELEASE in layout/run_native_drc.py"

mkroot m_klt_flow; sed -i '/^KLT_RELEASE=/d' "$TMP/m_klt_flow/layout/run_flow.sh"
run "KLT_RELEASE missing from run_flow.sh" 1 m_klt_flow "no KLT_RELEASE in layout/run_flow.sh"

mkroot m_klay_runner; sed -i '/^KLAYOUT_PIN = /d' "$TMP/m_klay_runner/layout/run_native_drc.py"
run "KLAYOUT_PIN missing from run_native_drc.py" 1 m_klay_runner "no KLAYOUT_PIN in layout/run_native_drc.py"

mkroot m_klay_flow; sed -i '/^KLAYOUT_PIN=/d' "$TMP/m_klay_flow/layout/run_flow.sh"
run "KLAYOUT_PIN missing from run_flow.sh" 1 m_klay_flow "no KLAYOUT_PIN in layout/run_flow.sh"

# one run, both pins skewed: every skew reported, not just the first
mkroot both_skew "0.8.0" "0.29.0"
if out="$(bash "$CHECKER" --root "$TMP/both_skew" 2>&1)"; then got=0; else got=1; fi
if [ "$got" -eq 1 ] \
   && printf '%s\n' "$out" | grep -qF "pins '0.8.0', layout/run_flow.sh KLT_RELEASE is $L" \
   && printf '%s\n' "$out" | grep -qF "pins KLayout '0.29.0', layout/run_flow.sh KLAYOUT_PIN is $KLAY" \
   && [ "$(printf '%s\n' "$out" | grep -c 'FAIL:')" -eq 2 ]; then
  echo "PASS: both pins skewed in one run are both reported"; pass=$((pass+1))
else
  echo "FAIL: both pins skewed in one run (exit-class $got, output below)"; printf '%s\n' "$out" | sed 's/^/    /'; fail=$((fail+1))
fi

mkroot tools_skew
sed -i "s/klayout-tools==$S/klayout-tools==0.8.0/" "$TMP/tools_skew/signoff/README.md"
run "signoff-site drift is judged against the signoff pin" 1 tools_skew \
  "signoff/README.md pins 'klayout-tools==0.8.0 ', the signoff pin is $S"

mkroot quoted; sed -i "s/^KLAYOUT_PIN=\"$KLAY\"$/KLAYOUT_PIN='$KLAY'/" "$TMP/quoted/layout/run_flow.sh"
run "differently quoted pin reads as missing (fail closed)" 1 quoted "no KLAYOUT_PIN in layout/run_flow.sh"

mkroot readme_tools_skew
sed -i "0,/klayout-tools==$S/s//klayout-tools==0.8.0/" "$TMP/readme_tools_skew/README.md"
run "klayout-tools== drift in a README.md signoff line still fails" 1 readme_tools_skew \
  "README.md names 'klayout-tools==0.8.0 ' in a signoff line; the signoff pin is $S"

mkroot readme_klay_skew
sed -i "s/klayout==$KLAY/klayout==0.29.0/" "$TMP/readme_klay_skew/layout/README.md"
run "klayout== drift in layout/README.md prose still fails" 1 readme_klay_skew \
  "layout/README.md pins KLayout 'klayout==0.29.0 ', layout/run_flow.sh KLAYOUT_PIN is $KLAY"

mkroot dev_prose
printf '`is_release: false`; at the 0.9.2 bump it was `0.9.2.dev1022+g2a9c52b27ce7`).\n' \
  >> "$TMP/dev_prose/layout/README.md"
run "dev-build version prose in layout/README.md does not trip the gate" 0 dev_prose \
  "ok: klt pins are consistent (signoff $S, layout $L)"

# one run, both README pins drifted: every skew reported, not just the first
mkroot readme_both_skew
sed -i "0,/klayout-tools==$S/s//klayout-tools==0.8.0/" "$TMP/readme_both_skew/README.md"
sed -i "s/klayout==$KLAY/klayout==0.29.0/" "$TMP/readme_both_skew/layout/README.md"
if out="$(bash "$CHECKER" --root "$TMP/readme_both_skew" 2>&1)"; then got=0; else got=1; fi
if [ "$got" -eq 1 ] \
   && printf '%s\n' "$out" | grep -qF "README.md names 'klayout-tools==0.8.0 ' in a signoff line; the signoff pin is $S" \
   && printf '%s\n' "$out" | grep -qF "layout/README.md pins KLayout 'klayout==0.29.0 ', layout/run_flow.sh KLAYOUT_PIN is $KLAY" \
   && [ "$(printf '%s\n' "$out" | grep -c 'FAIL:')" -eq 2 ]; then
  echo "PASS: both README pins drifted in one run are both reported"; pass=$((pass+1))
else
  echo "FAIL: both README pins drifted in one run (exit-class $got, output below)"; printf '%s\n' "$out" | sed 's/^/    /'; fail=$((fail+1))
fi

# issue #339: the docstring pin in run_native_drc.py must gate like any other
mkroot drc_docstring_skew
sed -i "0,/klayout-tools==$L/s//klayout-tools==0.8.0/" "$TMP/drc_docstring_skew/layout/run_native_drc.py"
run "docstring klayout-tools== drift in run_native_drc.py still fails (#339)" 1 drc_docstring_skew \
  "layout/run_native_drc.py pins 'klayout-tools==0.8.0 ', the layout pin is $L"

# issue #341: the signoff README's line-8 prose pin must gate on its own —
# skew it while the pip-install line stays correct
mkroot signoff_prose_skew
sed -i 's/pinned `klayout-tools=='"$S"'/pinned `klayout-tools==0.8.0/' "$TMP/signoff_prose_skew/signoff/README.md"
run "signoff README Consumes-prose pin drift still fails (#341)" 1 signoff_prose_skew \
  "signoff/README.md pins 'klayout-tools==$S klayout-tools==0.8.0 ', the signoff pin is $S"

# issue #341: the README reproduction-index comment pin must gate on its own —
# skew it while the uvx line stays correct
mkroot readme_comment_skew
sed -i 's/needs klayout-tools=='"$S"'/needs klayout-tools==0.8.0/' "$TMP/readme_comment_skew/README.md"
run "README reproduction-index comment pin drift still fails (#341)" 1 readme_comment_skew \
  "README.md names 'klayout-tools==0.8.0 ' in a signoff line; the signoff pin is $S"

# issue #310: the layout sites are judged against the layout pin
mkroot layout_readme_skew
sed -i "s/klayout-tools==$L/klayout-tools==0.8.0/" "$TMP/layout_readme_skew/layout/README.md"
run "layout-site drift is judged against the layout pin" 1 layout_readme_skew \
  "layout/README.md pins 'klayout-tools==0.8.0 ', the layout pin is $L"

mkroot readme_layout_line
sed -i "s/--from klayout-tools==$L/--from klayout-tools==$S/" "$TMP/readme_layout_line/README.md"
run "README.md layout line naming the signoff release fails" 1 readme_layout_line \
  "README.md names 'klayout-tools==$S ' in a layout line; the layout pin is $L"

mkroot readme_no_layout
sed -i '/layout evidence/d' "$TMP/readme_no_layout/README.md"
run "README.md that stops naming the layout pin fails" 1 readme_no_layout \
  "README.md does not name the layout klt pin"

mkroot readme_no_signoff
sed -i '/^| klayout-tools (`klt`), signoff/d; /check-signoff.sh/d' "$TMP/readme_no_signoff/README.md"
run "README.md that stops naming the signoff pin fails" 1 readme_no_signoff \
  "README.md does not name the signoff klt pin"

mkroot check_signoff_skew
sed -i "s/klayout-tools==$S/klayout-tools==0.8.0/" "$TMP/check_signoff_skew/.github/scripts/check-signoff.sh"
run "check-signoff.sh pin drift fails" 1 check_signoff_skew \
  ".github/scripts/check-signoff.sh pins 'klayout-tools==0.8.0 ', the signoff pin is $S"

mkroot yml_skew
sed -i '0,/klayout-tools=='"$S"'/s//klayout-tools==0.8.0/' "$TMP/yml_skew/.github/workflows/signoff.yml"
run "signoff.yml installs that skew from each other fail" 1 yml_skew \
  ".github/workflows/signoff.yml pins 'klayout-tools==$S klayout-tools==0.8.0 ', the signoff pin is 0.8.0"

# issue #310 / #100: a layout pin moved without re-minting the evidence
version_file=layout/lna_core/klt_version.json
item9=signoff/attest/item9.json
L=0.10.14 mkroot stale_mint
cp "$TMP/ok/$version_file" "$TMP/stale_mint/$version_file"
run "layout pin moved but klt_version.json still records the old release" 1 stale_mint \
  "$version_file: version is '$L', expected '0.10.14'"

# issue #310: a signoff pin moved without re-attesting item 9
S=0.10.15 mkroot stale_attest
cp "$TMP/ok/$item9" "$TMP/stale_attest/$item9"
run "signoff pin moved but item9.json still declares the old release" 1 stale_attest \
  "$item9: pins.tools.klt is '$S', expected '0.10.15'"

# and the matching complete layout bump passes: every site and the evidence
L=0.10.14 mkroot layout_bumped
run "layout pin moved at every site with re-minted evidence passes" 0 layout_bumped \
  "ok: klt pins are consistent (signoff $S, layout 0.10.14)"

# a partial regeneration: everything moved, one report left at the old release
for r in $REPORTS; do
  rm -rf "$TMP/partial"; cp -r "$TMP/layout_bumped" "$TMP/partial"
  sed -i "s/\"0.10.14\"/\"$L\"/" "$TMP/partial/layout/lna_core/$r.json"
  run "partial layout regeneration: $r.json still from the old release" 1 partial \
    "layout/lna_core/$r.json: provenance.klt_version is '$L', expected '0.10.14'"
done

mkroot no_report; rm "$TMP/no_report/layout/lna_core/drc_report.json"
run "a governed layout report that is missing fails" 1 no_report \
  "layout/lna_core/drc_report.json: cannot read JSON"

mkroot misplaced
printf '{"pins": {"klt": "%s", "tools": {"ngspice": "46"}}}\n' "$S" > "$TMP/misplaced/$item9"
run "a matching version at pins.klt cannot supply the attestation pin" 1 misplaced \
  "$item9: pins.tools.klt"

mkroot compact
printf '{"pins":{"tools":{"klt":"%s"}}}\n' "$S" > "$TMP/compact/$item9"
run "a compact JSON attestation pin passes" 0 compact

mkroot truncated
sed '/"reinstall_spec"/q' "$TMP/ok/$version_file" > "$TMP/truncated/$version_file"
run "a partial version record containing the reinstall spec fails" 1 truncated \
  "$version_file: cannot read JSON"

for field in version package_version git_tag reinstall_spec; do
  mkroot "wrong_$field"
  sed -i "/\"$field\":/s/$L/0.8.0/" "$TMP/wrong_$field/$version_file"
  run "a stale $field in the version record fails" 1 "wrong_$field" "$version_file: $field "
done

mkroot release_type
sed -i 's/"is_release": true/"is_release": 1/' "$TMP/release_type/$version_file"
run "the layout release flag must be a JSON boolean" 1 release_type "$version_file: is_release"

# the runset runners' own pins, each tied to its report and README.md prose
for pair in "runset $R" "committed $C"; do
  read -r n v <<< "$pair"
  script="layout/run_lvs_$n.sh"

  mkroot "prose_$n"; sed -i "s|\($script) produces with klt \)$v|\10.10.13|" "$TMP/prose_$n/README.md"
  run "$n: stale release in README.md prose fails" 1 "prose_$n" \
    "README.md says $script produces with klt '0.10.13 ', its KLT_RELEASE is $v"

  mkroot "gone_$n"; sed -i "s|$script) produces with|$script) writes|" "$TMP/gone_$n/README.md"
  run "$n: README.md that stops naming the release fails" 1 "gone_$n" \
    "README.md says $script produces with klt 'nothing'"

  mkroot "report_$n"; sed -i "s/$v/0.10.13/" "$TMP/report_$n/layout/lna_core/lvs_${n}_report.json"
  run "$n: report minted by another release fails" 1 "report_$n" \
    "lvs_${n}_report.json: provenance.klt_version is '0.10.13', expected '$v'"

  mkroot "home_$n"; sed -i '/^KLT_RELEASE=/d' "$TMP/home_$n/$script"
  run "$n: missing KLT_RELEASE fails" 1 "home_$n" "no KLT_RELEASE in $script"
done

echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
