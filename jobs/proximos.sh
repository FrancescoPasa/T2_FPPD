#!/bin/bash
# Roda uma vez (no frontend) e termina: mostra o estado das medições e
# submete as próximas configurações enquanto houver vaga na fila (máx. 2).
# Uso: bash ~/t2/proximos.sh

cd ~/t2 || exit 1
LIMITE=2
ORDEM="1x2 1x4 1x6 1x8 2x8 4x8 2x4 4x2 1x16 1x32"

na_fila() { squeue -h -u "$USER" -o "%j" | grep -qx "$1"; }
qtd_fila() { squeue -h -u "$USER" | wc -l; }

# estado de um .out: reps com N=5000 concluídas e se o job chegou ao fim
estado() {
  local f=$1
  local reps; reps=$(grep -c -E '^TEMPOS|^Tempo total' "$f")
  local n500; n500=$(grep -c -E 'N=5000' "$f")
  local fim="incompleto"; grep -q '^Fim:' "$f" && fim="terminou"
  echo "$(basename "$f"): $reps/10 repetições (N=5000 em $n500), $fim"
}

echo "=== Fila ==="
squeue -u "$USER"
echo
echo "=== Resultados ==="
for f in sequencial/sequencial.*.out paralelo/par_*.out; do
  [ -e "$f" ] && estado "$f"
done
echo

echo "=== Submissões ==="
pendentes=""
for c in $ORDEM; do
  ls paralelo/par_"$c".[0-9]*.out >/dev/null 2>&1 && continue   # já rodou
  na_fila "par_$c" && continue                                  # já na fila
  pendentes="$pendentes $c"
done
for c in $pendentes; do
  if [ "$(qtd_fila)" -ge "$LIMITE" ]; then break; fi
  (cd paralelo && sbatch "par_$c.job")
done
restantes=""
for c in $pendentes; do na_fila "par_$c" || restantes="$restantes $c"; done
[ -z "$pendentes" ] && echo "Todas as configurações já foram submetidas."
[ -n "$restantes" ] && echo "Ainda faltam submeter:$restantes"
echo
squeue -u "$USER"
