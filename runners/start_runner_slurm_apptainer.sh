#!/usr/bin/env bash
# Start the faire runner image under Apptainer with the host SLURM client
# (binaries, plugins, config, munge) bound in. SLURM paths are detected from
# the host; override with SLURM_BIN_DIR / SLURM_LIB_DIR / SLURM_CONF_DIR.
set -euo pipefail

IMAGE="${FAIRE_RUNNER_IMAGE:-docker://ghcr.io/neurofedr8/faire:latest-runner}"

# --- binaries ---------------------------------------------------------------
if [ -z "${SLURM_BIN_DIR:-}" ]; then
  sbatch_path="$(command -v sbatch || true)"
  [ -n "$sbatch_path" ] || { echo "sbatch not found in PATH; set SLURM_BIN_DIR" >&2; exit 1; }
  SLURM_BIN_DIR="$(dirname "$(readlink -f "$sbatch_path")")"
fi
SLURM_PREFIX="$(dirname "$SLURM_BIN_DIR")"

# --- plugin libraries (lib64/slurm or lib/slurm, else ldconfig) --------------
if [ -z "${SLURM_LIB_DIR:-}" ]; then
  for d in "$SLURM_PREFIX/lib64/slurm" "$SLURM_PREFIX/lib/slurm" \
           /usr/lib64/slurm /usr/lib/slurm /usr/lib/x86_64-linux-gnu/slurm; do
    [ -d "$d" ] && { SLURM_LIB_DIR="$d"; break; }
  done
fi

# --- config dir (SLURM_CONF, scontrol, then common locations) ---------------
if [ -z "${SLURM_CONF_DIR:-}" ]; then
  conf="${SLURM_CONF:-}"
  if [ -z "$conf" ] && command -v scontrol >/dev/null; then
    # awk reads to EOF: exiting early would SIGPIPE scontrol and, under
    # pipefail, silently end the script
    conf="$(scontrol show config 2>/dev/null | awk -F'= *' '/^SLURM_CONF/ && !seen {print $2; seen=1}')"
  fi
  if [ -n "$conf" ] && [ -e "$conf" ]; then
    SLURM_CONF_DIR="$(dirname "$(readlink -f "$conf")")"
  else
    for d in /etc/slurm /etc/slurm-llnl "$SLURM_PREFIX/etc"; do
      [ -d "$d" ] && { SLURM_CONF_DIR="$d"; break; }
    done
  fi
fi

# --- munge ------------------------------------------------------------------
munge_lib="$(ldconfig -p 2>/dev/null | awk '/libmunge\.so\.2 / && !seen {print $NF; seen=1}')"
[ -n "$munge_lib" ] || for f in /usr/lib64/libmunge.so.2 /usr/lib/x86_64-linux-gnu/libmunge.so.2; do
  [ -e "$f" ] && { munge_lib="$f"; break; }
done

binds=(-B /etc/passwd -B /etc/group)
[ -n "${SLURM_CONF_DIR:-}" ] && binds+=(-B "$SLURM_CONF_DIR/")
[ -d /run/munge ] && binds+=(-B /run/munge/)
bins=()
for b in sbatch srun squeue scancel; do
  [ -e "$SLURM_BIN_DIR/$b" ] && bins+=("$SLURM_BIN_DIR/$b")
done
[ ${#bins[@]} -gt 0 ] && binds+=(-B "$(IFS=,; echo "${bins[*]}")")
[ -n "${SLURM_LIB_DIR:-}" ] && binds+=(-B "$SLURM_LIB_DIR/")
[ -n "$munge_lib" ] && binds+=(-B "$munge_lib")

echo "SLURM bin: $SLURM_BIN_DIR | lib: ${SLURM_LIB_DIR:-none} | conf: ${SLURM_CONF_DIR:-none} | munge: ${munge_lib:-none}" >&2

exec apptainer exec --no-home "${binds[@]}" "$IMAGE" gitlab-runner run --config config.apptainer.toml
