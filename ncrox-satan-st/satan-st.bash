# Bash function for requesting Android all-files consent and exposing shared storage.
# The package name is injected from Context#getPackageName by the app bootstrap.
satan-st() (
    local package_name="${SATAN_ST_PACKAGE:-}"
    local home_dir="${HOME:-}"
    local storage_dir shared_link lock_dir target="/storage/emulated/0" physical_home ack
    umask 077

    if [[ ! "$package_name" =~ ^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$ ]]; then
        printf 'satan-st: identificador do app ausente ou inválido; operação cancelada.\n' >&2
        return 2
    fi
    if [[ -z "$home_dir" || "$home_dir" == "/" || "$home_dir" != /* || ! -d "$home_dir" ]]; then
        printf 'satan-st: HOME não é um diretório absoluto válido; operação cancelada.\n' >&2
        return 2
    fi
    physical_home=$(cd -P -- "$home_dir" 2>/dev/null && pwd -P) || {
        printf 'satan-st: não foi possível validar HOME; operação cancelada.\n' >&2
        return 2
    }
    if [[ -z "$physical_home" || "$physical_home" == "/" ]]; then
        printf 'satan-st: HOME físico não é seguro; operação cancelada.\n' >&2
        return 2
    fi
    home_dir="$physical_home"
    storage_dir="${home_dir%/}/storage"
    shared_link="${storage_dir}/shared"
    lock_dir="${home_dir%/}/.satan-st.lock"

    if ! command -v am >/dev/null 2>&1; then
        printf 'satan-st: comando Android "am" indisponível; não foi possível abrir as configurações.\n' >&2
        return 127
    fi
    # mkdir is the atomic lock acquisition: concurrent satan-st calls fail closed.
    # A stale lock after a forced kill also fails closed and must not be auto-removed.
    if ! mkdir -- "$lock_dir" 2>/dev/null; then
        printf 'satan-st: outra configuração está em andamento ou há um bloqueio antigo em %s; nada foi alterado.\n' "$lock_dir" >&2
        return 1
    fi
    trap 'rmdir -- "$lock_dir" 2>/dev/null || true' EXIT

    # Preflight collisions before opening Android Settings. Never follow storage symlinks.
    if [[ -L "$storage_dir" || ( -e "$storage_dir" && ! -d "$storage_dir" ) ]]; then
        printf 'satan-st: %s existe e não é um diretório seguro; nada foi alterado.\n' "$storage_dir" >&2
        return 1
    fi
    if [[ -e "$shared_link" || -L "$shared_link" ]]; then
        if ! { [[ -L "$shared_link" ]] && command -v readlink >/dev/null 2>&1 \
            && [[ "$(readlink "$shared_link" 2>/dev/null)" == "$target" ]]; }; then
            printf 'satan-st: %s já existe; não será substituído.\n' "$shared_link" >&2
            return 1
        fi
    fi

    if ! am start -a android.settings.MANAGE_APP_ALL_FILES_ACCESS_PERMISSION -d "package:${package_name}"; then
        printf 'satan-st: falha ao abrir a tela de acesso a todos os arquivos para %s.\n' "$package_name" >&2
        return 1
    fi
    printf 'satan-st: conceda ou cancele o acesso nas Configurações, volte ao terminal e pressione Enter.\n'
    printf 'satan-st: a escolha e a permissão não podem ser verificadas por este comando.\n'
    if ! IFS= read -r ack; then
        printf 'satan-st: confirmação não recebida; link não criado.\n' >&2
        return 1
    fi

    # Re-check after returning from Settings. mkdir/ln are non-replacing operations.
    if [[ -L "$storage_dir" || ( -e "$storage_dir" && ! -d "$storage_dir" ) ]]; then
        printf 'satan-st: %s mudou e não é um diretório seguro; nada foi alterado.\n' "$storage_dir" >&2
        return 1
    fi
    if [[ ! -d "$storage_dir" ]] && ! mkdir -- "$storage_dir" 2>/dev/null; then
        printf 'satan-st: não foi possível criar %s; nenhum destino existente foi substituído.\n' "$storage_dir" >&2
        return 1
    fi
    if [[ -L "$storage_dir" || ! -d "$storage_dir" ]]; then
        printf 'satan-st: diretório de armazenamento mudou durante a configuração; link não criado.\n' >&2
        return 1
    fi
    local actual_storage
    actual_storage=$(cd -P -- "$storage_dir" 2>/dev/null && pwd -P) || {
        printf 'satan-st: não foi possível validar o diretório de armazenamento.\n' >&2
        return 1
    }
    if [[ "$actual_storage" != "$storage_dir" ]]; then
        printf 'satan-st: diretório de armazenamento resolveu para outro destino; link não criado.\n' >&2
        return 1
    fi

    if [[ -e "$shared_link" || -L "$shared_link" ]]; then
        if [[ -L "$shared_link" ]] && command -v readlink >/dev/null 2>&1 \
            && [[ "$(readlink "$shared_link" 2>/dev/null)" == "$target" ]]; then
            printf 'satan-st: link já existe e foi preservado: %s\n' "$shared_link"
            printf 'satan-st: permissão e acesso não verificados; confira as Configurações.\n'
            return 0
        fi
        printf 'satan-st: %s apareceu durante a configuração; não será substituído.\n' "$shared_link" >&2
        return 1
    fi
    if ! ln -s -- "$target" "$shared_link"; then
        printf 'satan-st: não foi possível criar %s; nenhum destino existente foi substituído.\n' "$shared_link" >&2
        return 1
    fi
    printf 'satan-st: link criado: %s -> %s\n' "$shared_link" "$target"
    printf 'satan-st: permissão e acesso ao armazenamento não verificados.\n'
    return 0
)
