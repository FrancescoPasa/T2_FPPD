"""Lê os .out dos jobs (sequencial.<job>.out e par_<n>x<k>.<job>.out), gera
analise/execucoes.csv, analise/tabela.csv e os gráficos em analise/.

Uso (na raiz do projeto):  python analise/analisa.py [pasta_com_os_out]   (padrão: .)
Requer: matplotlib (pip install matplotlib)

Nada aqui estima ou inventa valores: tudo vem dos arquivos de saída dos jobs.
Execuções com N diferente de 5000 (testes com -n 500) são ignoradas.
"""
import csv, glob, os, re, statistics as st, sys
try:  # gráficos PNG só se o matplotlib estiver instalado
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    plt = None
    print("AVISO: matplotlib não instalado; gerando só os CSV (sem PNG).")

DIR = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)))
N_OFICIAL = int(os.environ.get("N_OFICIAL", 5000))  # só para testes locais

RE_JOB = re.compile(r"^Job:\s+(\d+)")
RE_CFG = re.compile(r"CONFIG nodes=(\d+) ppn=(\d+) procs=(\d+)")
RE_REP = re.compile(r"^== Repetição (\d+)")
RE_N = re.compile(r"^(Sequencial|Paralelo): N=(\d+)")
RE_SEQ_GER = re.compile(r"Tempo de geração:\s+([\d.]+) s")
RE_SEQ_MUL = re.compile(r"Tempo de multiplicação:\s+([\d.]+) s")
RE_SEQ_TOT = re.compile(r"Tempo total:\s+([\d.]+) s")
RE_TEMPOS = re.compile(r"TEMPOS procs=(\d+) total=([\d.]+) geracao=([\d.]+) "
                       r"distribuicao=([\d.]+) calculo=([\d.]+) coleta=([\d.]+)")
RE_CALCR = re.compile(r"CALC_RESUMO min=([\d.]+) max=([\d.]+)")
RE_VERIF = re.compile(r"^\s+(C\[.*?\]\[.*?\]|Checksum)\s+=\s+(\S+)")

linhas, verifs = [], {}
arquivos = sorted(set(glob.glob(os.path.join(DIR, "**", "*.out"), recursive=True)))
for path in arquivos:
    nome = os.path.basename(path)
    if not (nome.startswith("sequencial.") or nome.startswith("par_")):
        continue
    job = cfg = rep = None
    n = None
    atual = None  # execução em andamento
    for l in open(path, encoding="utf-8", errors="replace").read().splitlines():
        if m := RE_JOB.match(l): job = m.group(1)
        if m := RE_CFG.search(l): cfg = tuple(map(int, m.groups()))
        if m := RE_REP.match(l): rep = int(m.group(1))
        if m := RE_N.match(l):
            n = int(m.group(2))
            base = dict(arquivo=nome, job=job, rep=rep, N=n)
            if m.group(1) == "Sequencial":
                atual = dict(base, config="seq", nos=1, proc_por_no=1, procs=1)
            else:
                atual = dict(base, config=f"{cfg[0]}x{cfg[1]}", nos=cfg[0], proc_por_no=cfg[1], procs=cfg[2])
            atual.update(total="", geracao="", distribuicao="", calculo="", coleta="",
                         calc_min="", calc_max="", checksum="")
            continue
        if atual is None:
            continue
        if m := RE_VERIF.match(l):
            atual.setdefault("_v", []).append(m.groups())
            if m.group(1) == "Checksum": atual["checksum"] = m.group(2)
        if m := RE_SEQ_GER.search(l): atual["geracao"] = float(m.group(1))
        if m := RE_SEQ_MUL.search(l): atual["calculo"] = float(m.group(1))
        if m := RE_SEQ_TOT.search(l): atual["total"] = float(m.group(1))
        if m := RE_TEMPOS.search(l):
            _, tot, g, d, c, co = m.groups()
            atual.update(total=float(tot), geracao=float(g), distribuicao=float(d),
                         calculo=float(c), coleta=float(co))
        if m := RE_CALCR.search(l):
            atual["calc_min"], atual["calc_max"] = map(float, m.groups())
        # fim de uma execução: sequencial termina no Checksum; paralela no CALC_RESUMO
        fim_seq = atual["config"] == "seq" and atual["checksum"] != ""
        fim_par = atual["config"] != "seq" and atual["calc_max"] != ""
        if fim_seq or fim_par:
            v = tuple(atual.pop("_v", []))
            if atual["N"] == N_OFICIAL and atual["total"] != "":
                linhas.append(atual)
                verifs.setdefault(v, []).append(f'{nome} rep {atual["rep"]}')
            atual = None

if not linhas:
    sys.exit(f"Nenhuma execução com N={N_OFICIAL} encontrada em {DIR}")

if len(verifs) == 1:
    print(f"Verificação idêntica em todas as {len(linhas)} execuções.")
else:
    print("ATENÇÃO: valores de verificação diferentes entre execuções!")
    for v, onde in verifs.items(): print(" ", v[-1] if v else None, "->", onde[:3], "...")

with open(os.path.join(OUT, "execucoes.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(linhas[0].keys())); w.writeheader(); w.writerows(linhas)

por_cfg = {}
for r in linhas: por_cfg.setdefault(r["config"], []).append(r)
for c, rs in por_cfg.items():
    if len(rs) < 10: print(f"AVISO: {c} tem só {len(rs)} repetições")

if "seq" not in por_cfg: sys.exit("Falta a execução sequencial (referência).")
seq = por_cfg["seq"]
Ts = st.median(r["total"] for r in seq)
f_seq = st.median(r["geracao"] / r["total"] for r in seq)   # fração sequencial medida
teto = 1 / f_seq
print(f"Sequencial: mediana={Ts:.3f}s  fração sequencial f={f_seq:.5f}  teto Amdahl={teto:.1f}")

med = lambda c, k="total": st.median(r[k] for r in por_cfg[c])
ordem = ["seq", "1x2", "1x4", "1x6", "1x8", "2x8", "4x8", "2x4", "4x2", "1x16", "1x32"]
tab = []
for c in ordem:
    if c not in por_cfg: print(f"AVISO: configuração {c} ausente"); continue
    rs = por_cfg[c]; t = [r["total"] for r in rs]; p = rs[0]["procs"]
    S = Ts / st.median(t)
    tab.append(dict(config=c, nos=rs[0]["nos"], processos=p, n_reps=len(t),
                    mediana=round(st.median(t), 3), minimo=round(min(t), 3), maximo=round(max(t), 3),
                    speedup=round(S, 3), eficiencia=round(S / p, 3)))
with open(os.path.join(OUT, "tabela.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(tab[0].keys())); w.writeheader(); w.writerows(tab)
for t in tab: print(t)

# ---- tempos por fase e desbalanceamento (medianas por configuração) ----
fz = []
for c in ordem:
    if c not in por_cfg or c == "seq": continue
    rs = por_cfg[c]
    t = [r["total"] for r in rs]
    fz.append(dict(config=c, procs=rs[0]["procs"],
                   geracao=round(med(c, "geracao"), 3), distribuicao=round(med(c, "distribuicao"), 3),
                   calculo=round(med(c, "calculo"), 3), coleta=round(med(c, "coleta"), 3),
                   calc_min=round(med(c, "calc_min"), 3), calc_max=round(med(c, "calc_max"), 3),
                   desbalanceamento=round(st.median(r["calc_max"] / r["calc_min"] for r in rs), 3),
                   variacao_pct=round(100 * (max(t) - min(t)) / st.median(t), 1)))
with open(os.path.join(OUT, "fases.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(fz[0].keys())); w.writeheader(); w.writerows(fz)
for x in fz: print(x)
sq = [r["total"] for r in seq]
print(f"seq: geracao mediana={st.median(r['geracao'] for r in seq):.3f}s variacao={100*(max(sq)-min(sq))/Ts:.1f}%")

if plt is None:
    sys.exit(0)

# ---- speedup (log-log) e eficiência: série de escalabilidade ----
esc = [c for c in ["1x2", "1x4", "1x6", "1x8", "2x8", "4x8"] if c in por_cfg]
P = [por_cfg[c][0]["procs"] for c in esc]
S = [Ts / med(c) for c in esc]
Smin = [Ts / max(r["total"] for r in por_cfg[c]) for c in esc]
Smax = [Ts / min(r["total"] for r in por_cfg[c]) for c in esc]
pp = [1, 2, 4, 8, 16, 32, 64]
plt.figure(figsize=(6, 4.5))
plt.loglog(pp, pp, "k--", label="ideal")
plt.loglog(pp, [1 / (f_seq + (1 - f_seq) / p) for p in pp], "r:", label=f"Amdahl (f={f_seq:.4f})")
plt.axhline(teto, color="r", lw=0.6, alpha=0.5)
plt.errorbar(P, S, yerr=[[s - a for s, a in zip(S, Smin)], [b - s for s, b in zip(S, Smax)]],
             fmt="o-", capsize=3, label="medido (mediana, min–max)")
plt.xticks(pp, pp); plt.yticks(pp, pp)
plt.xlabel("processos"); plt.ylabel("speedup"); plt.grid(True, which="both", alpha=.3)
plt.legend(); plt.tight_layout(); plt.savefig(os.path.join(OUT, "speedup.png"), dpi=150)

plt.figure(figsize=(6, 4))
plt.plot(P, [s / p for s, p in zip(S, P)], "o-")
plt.axhline(1, color="k", ls="--"); plt.ylim(0, 1.1)
plt.xticks(P, esc, rotation=0); plt.xlabel("configuração (nós × proc/nó)"); plt.ylabel("eficiência")
plt.grid(alpha=.3); plt.tight_layout(); plt.savefig(os.path.join(OUT, "eficiencia.png"), dpi=150)

# ---- tempo por fase: rede e processos por núcleo ----
def fases(series, nome, arq):
    cs = [c for c in series if c in por_cfg]
    fs = ["geracao", "distribuicao", "calculo", "coleta"]
    base = [0] * len(cs)
    plt.figure(figsize=(6, 4))
    for fz in fs:
        v = [med(c, fz) for c in cs]
        plt.bar(cs, v, bottom=base, label=fz); base = [a + b for a, b in zip(base, v)]
    plt.ylabel("tempo (s) – mediana"); plt.title(nome); plt.legend(); plt.tight_layout()
    plt.savefig(f"{OUT}/{arq}", dpi=150)

fases(["1x8", "2x4", "4x2"], "Série de rede (8 processos)", "fases_rede.png")
fases(["1x8", "1x16", "1x32"], "Série de processos por núcleo (1 nó)", "fases_procs_nucleo.png")
print("Gerados: analise/execucoes.csv, tabela.csv, speedup.png, eficiencia.png, fases_*.png")
