export TMPDIR=/dev/shm/rb693 PATH=/dev/shm/rb693/klt-0.10.9:$PATH PDK_ROOT=/home/ubuntu/share/pdk KLT_SIM_BACKEND=batch
cd /dev/shm/rb693/repo/sim/lna-core-envelope; R=rb-20261230-144142-fff49458; C=$PWD/corners/$R
reqs=(); for q in $PWD/netlist-snapshots/$R/*.request.json; do st=$(basename $q .request.json); [ -f $C/$st.report.json ] || reqs+=("$q"); done
# array first: it is the sizing the bracket was filed for
mapfile -t reqs < <(printf '%s\n' "${reqs[@]}" | sort -r)
klt sim --batch-set "${reqs[@]}" --max-in-flight 16 --wait-for-capacity 1800 -o $C --format json > $C/batch-set-envelope.json 2> $C/batch-set.stderr.log
echo $? > /dev/shm/rb693/resume.exit
