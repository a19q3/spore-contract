#!/bin/sh
# Build a complete set in isolation before publishing the plan and its ELFs.
set -eu
cd "$(dirname "$0")/.."

profile=debug
pending_option=
message_format=
keep_cargo_stage=false
keep_timings=false
for arg do
    shift
    case "$pending_option" in
        --target-dir)
            export CARGO_TARGET_DIR="$arg"
            pending_option=
            continue
            ;;
        --message-format)
            arg="--message-format=$arg"
            pending_option=
            ;;
    esac
    case "$arg" in
        --target-dir|--message-format) pending_option=$arg ;;
        --target-dir=*) export CARGO_TARGET_DIR="${arg#*=}" ;;
        --message-format=*)
            format=${arg#*=}
            if [ -z "$format" ]; then
                echo "--message-format requires a format" >&2
                exit 1
            fi
            message_format=${message_format:+$message_format,}$format
            ;;
        --release) profile=release; set -- "$@" "$arg" ;;
        --timings|--timings=*)
            keep_cargo_stage=true
            keep_timings=true
            set -- "$@" "$arg"
            ;;
        *) set -- "$@" "$arg" ;;
    esac
done
if [ -n "$pending_option" ]; then
    echo "$pending_option requires a value" >&2
    exit 1
fi

# Match Cargo's case-insensitive format parsing.
message_format=$(printf '%s' "$message_format" | LC_ALL=C tr 'A-Z' 'a-z')
case "$message_format" in
    json*) keep_cargo_stage=true ;;
esac

# Spore must emit Cargo artifact metadata even with a human diagnostics setting.
case "$message_format" in
    ""|human) spore_format=json-render-diagnostics ;;
    short) spore_format=json-render-diagnostics,json-diagnostic-short ;;
    *) spore_format=$message_format ;;
esac
runner=${SPORE_BUILD_RUNNER:-cross}
target=riscv64imac-unknown-none-elf
: "${SPORE_DEPLOYMENT_MANIFEST:?set a reviewed code Type ID plan (VM tests use deployment/type-ids.fixture.toml)}"

mkdir -p build
stage=$(mktemp -d "build/.$profile.XXXXXXXX")
cargo_stage=
cleanup() {
    if [ -n "$cargo_stage" ]; then
        if "$keep_cargo_stage"; then
            printf 'Cargo outputs retained at %s\n' "$cargo_stage" >&2
        else
            rm -rf "$cargo_stage"
        fi
    fi
    rm -rf "$stage"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$stage/artifacts"
cp "$SPORE_DEPLOYMENT_MANIFEST" "$stage/type-ids.toml"
export SPORE_DEPLOYMENT_MANIFEST="$stage/type-ids.toml"
optional_contracts=$(python3 scripts/type-id-plan.py "$SPORE_DEPLOYMENT_MANIFEST" "$stage/artifacts/code-type-ids.json")

# Resolve Cargo's effective target root before isolating this build's outputs.
metadata=$(cargo metadata --locked --no-deps --format-version 1)
target_root=$(printf '%s\n' "$metadata" | python3 -c 'import json,sys; print(json.load(sys.stdin)["target_directory"])')
mkdir -p "$target_root"
cargo_stage=$(mktemp -d "$target_root/.spore-contracts.XXXXXXXX")
export CARGO_TARGET_DIR="$cargo_stage"
for contract in spore_extension_rust cluster $optional_contracts spore mutant_equipment mutant_probe; do
    if [ "$contract" = spore ]; then
        build_status=0
        "$runner" build --locked --target "$target" -p "$contract" "$@" \
            --message-format="$spore_format" > "$stage/spore-build.json" || build_status=$?
        case "$message_format" in
            json*) cat "$stage/spore-build.json" ;;
        esac
        if [ "$build_status" -ne 0 ]; then
            exit "$build_status"
        fi
        python3 scripts/cargo-build-network.py < "$stage/spore-build.json" > "$stage/artifacts/network"
    else
        "$runner" build --locked --target "$target" -p "$contract" "$@" \
            ${message_format:+"--message-format=$message_format"}
    fi
    cp "$cargo_stage/$target/$profile/$contract" "$stage/artifacts/$contract"
    if "$keep_timings" && [ -f "$cargo_stage/cargo-timings/cargo-timing.html" ]; then
        cp "$cargo_stage/cargo-timings/cargo-timing.html" "$cargo_stage/cargo-timings/$contract.html"
    fi
done
python3 scripts/code-hashes.py "$stage/artifacts" >/dev/null

python3 scripts/publish-contracts.py "$stage/artifacts" "build/$profile" cluster_proxy cluster_agent
