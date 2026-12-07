#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

config=.训练密钥.env
if [[ ! -f "$config" ]]; then
    umask 077
    random_key() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }
    printf 'ERP_DB_PASSWORD=%s\nERP_DB_ROOT_PASSWORD=%s\nERP_RESET_KEY=%s\n' \
        "$(random_key)" "$(random_key)" "$(random_key)" > "$config"
fi

build_image() {
    local image=$1 dockerfile=$2
    if ! docker image inspect "$image" >/dev/null 2>&1; then
        docker build -f "$dockerfile" -t "$image" .
    fi
}

start_instance() {
    local name=$1 bind=$2 web_port=$3 reset_port=$4 performance=$5
    ERP_BIND="$bind" ERP_WEB_PORT="$web_port" ERP_RESET_PORT="$reset_port" ERP_TRAINING_PERFORMANCE="$performance" \
        ERP_TRAINING_VERSION="${ERP_TRAINING_VERSION:-v01}" \
        docker compose --env-file "$config" -p "erp-training-$name" up -d --no-build
    printf 'ERP http://%s:%s/，管理员重置 http://%s:%s/\n' "$bind" "$web_port" "${ERP_RESET_BIND:-$bind}" "$reset_port"
}

mode=${1:-双实例}
case "$mode" in
    功能|function|性能|performance|双实例|both)
        build_image erp-training-api:versions 构建/后端.Dockerfile
        build_image erp-training-web:versions 构建/前端.Dockerfile
        build_image erp-training-reset:versions 构建/重置.Dockerfile
        ;;
    *) printf '用法：%s [功能|性能|双实例]\n' "$0" >&2; exit 2 ;;
esac

case "$mode" in
    功能|function)
        start_instance function "${ERP_BIND:-${ERP_FUNCTION_BIND:-127.0.10.1}}" "${ERP_WEB_PORT:-13000}" "${ERP_RESET_PORT:-8080}" false
        ;;
    性能|performance)
        start_instance performance "${ERP_BIND:-${ERP_PERFORMANCE_BIND:-127.0.20.1}}" "${ERP_WEB_PORT:-13000}" "${ERP_RESET_PORT:-8080}" true
        ;;
    双实例|both)
        ERP_RESET_BIND= start_instance function 127.0.10.1 13000 8080 false
        ERP_RESET_BIND= start_instance performance 127.0.20.1 13000 8080 true
        ;;
esac
printf '重置密钥位于 %s 的 ERP_RESET_KEY。\n' "$config"
