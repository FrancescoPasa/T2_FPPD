#!/bin/bash
# Submissão automática das medições: a cada 2 minutos roda proximos.sh,
# que submete a próxima configuração quando abre vaga na fila (máx. 2 jobs).
# Para sozinho quando todas as configurações já rodaram e a fila está vazia.
#
# Iniciar (fica rodando depois do logout):
#   nohup setsid bash ~/t2/auto.sh > /dev/null 2>&1 < /dev/null &
# Acompanhar:  tail -40 ~/t2/auto.log
# Parar:       pkill -f t2/auto.sh

cd ~/t2 || exit 1
LOG=~/t2/auto.log
ORDEM="1x2 1x4 1x6 1x8 2x8 4x8 2x4 4x2 1x16 1x32"
echo $$ > ~/t2/auto.pid

todas_rodaram() {
  ls sequencial/sequencial.[0-9]*.out >/dev/null 2>&1 || return 1
  for c in $ORDEM; do
    ls paralelo/par_"$c".[0-9]*.out >/dev/null 2>&1 || return 1
  done
  return 0
}

echo "##### auto.sh iniciado em $(date)" >> "$LOG"
while true; do
  echo "----- $(date)" >> "$LOG"
  bash ~/t2/proximos.sh >> "$LOG" 2>&1
  if todas_rodaram && [ "$(squeue -h -u "$USER" | wc -l)" -eq 0 ]; then
    echo "##### Todas as medições terminaram em $(date)" >> "$LOG"
    break
  fi
  sleep 120
done
rm -f ~/t2/auto.pid
