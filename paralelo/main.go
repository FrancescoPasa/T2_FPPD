// Multiplicação de matrizes C = A x B com MPI (gompi).
//
// Divisão do trabalho: decomposição 1D por blocos de linhas.
//   - o rank r recebe nLin(r) = N/p linhas de A (+1 se r < N%p), o que
//     funciona para qualquer p, inclusive quando N não é divisível por p;
//   - B é necessária inteira em todos os processos e é difundida com um
//     broadcast em árvore binomial (log2 p passos) feito com Send/Recv,
//     pois o gompi não oferece MPI_Bcast;
//   - cada processo calcula seu bloco de linhas de C e envia ao rank 0.
//
// Medição (MPI_Wtime no rank 0, fases separadas por barreiras):
//
//	t0 (após barreira inicial) | geração | distribuição | barreira |
//	cálculo | barreira | coleta -> t4.  Total = t4 - t0.
//
// As barreiras garantem que cada fase termina quando o processo mais
// lento termina, então o total corresponde ao processo mais lento.
// O tempo de cálculo de cada processo é medido localmente e enviado ao rank 0.
package main

import (
	"flag"
	"fmt"
	"os"

	mpi "github.com/mvneves/gompi"
)

const (
	tagA     = 1
	tagB     = 2
	tagC     = 3
	tagTempo = 4
)

// linhas atribuídas ao rank r: [ini, fim)
func faixa(n, p, r int) (int, int) {
	base, resto := n/p, n%p
	ini := r*base + min(r, resto)
	fim := ini + base
	if r < resto {
		fim++
	}
	return ini, fim
}

// Broadcast em árvore binomial a partir do rank 0.
func bcastArvore(world interface {
	Send(interface{}, int, int) int
	Recv(interface{}, int, int) int
}, buf []float64, rank, size int) {
	// recebe do pai
	mask := 1
	for mask < size {
		if rank&mask != 0 {
			world.Recv(buf, rank-mask, tagB)
			break
		}
		mask <<= 1
	}
	// envia para os filhos
	mask >>= 1
	for mask > 0 {
		if rank+mask < size {
			world.Send(buf, rank+mask, tagB)
		}
		mask >>= 1
	}
}

func main() {
	n := flag.Int("n", 5000, "dimensão das matrizes")
	flag.Parse()
	N := *n

	mpi.Init()
	defer mpi.Finalize()
	world := mpi.NewComm(true)
	rank, size := world.GetRank(), world.GetSize()
	host, _ := os.Hostname()

	ini, fim := faixa(N, size, rank)
	nLin := fim - ini

	var A, B, C []float64
	var t0, t1, t2, t3, t4 float64

	world.Barrier()
	t0 = mpi.WTime()

	// ---------------- geração (só rank 0) ----------------
	if rank == 0 {
		A, B = geraMatrizes(N) // função da versão sequencial, sem alteração
		C = make([]float64, N*N)
	}
	t1 = mpi.WTime()

	// ---------------- distribuição ----------------
	if rank == 0 {
		for r := 1; r < size; r++ {
			ri, rf := faixa(N, size, r)
			if rf > ri {
				world.Send(A[ri*N:rf*N], r, tagA)
			}
		}
	} else {
		B = make([]float64, N*N)
		A = make([]float64, nLin*N)
		C = make([]float64, nLin*N)
		if nLin > 0 {
			world.Recv(A, 0, tagA)
		}
	}
	bcastArvore(world, B, rank, size)
	world.Barrier()
	t2 = mpi.WTime()

	// ---------------- cálculo ----------------
	tc0 := mpi.WTime()
	// multiplica (da sequencial) processa len(A)/N linhas: cada processo passa
	// o seu bloco de A e de C. No rank 0 (ini = 0) o bloco são as primeiras
	// linhas das matrizes completas, então o resultado já fica no lugar certo
	// de C; nos demais, A e C locais têm exatamente nLin linhas.
	multiplica(A[:nLin*N], B, C[:nLin*N], N)
	tCalc := mpi.WTime() - tc0
	world.Barrier()
	t3 = mpi.WTime()

	// ---------------- coleta ----------------
	if rank == 0 {
		for r := 1; r < size; r++ {
			ri, rf := faixa(N, size, r)
			if rf > ri {
				world.Recv(C[ri*N:rf*N], r, tagC)
			}
		}
	} else if nLin > 0 {
		world.Send(C, 0, tagC)
	}
	t4 = mpi.WTime()

	// ---------------- relatório (fora do tempo medido) ----------------
	if rank == 0 {
		fmt.Printf("Paralelo: N=%d, processos=%d, host=%s\n", N, size, host)
		calc := make([]float64, size)
		hosts := make([]string, size)
		linhas := make([]int, size)
		calc[0], hosts[0], linhas[0] = tCalc, host, nLin
		for r := 1; r < size; r++ {
			buf := make([]float64, 1)
			world.Recv(buf, r, tagTempo)
			var h string
			world.Recv(&h, r, tagTempo)
			calc[r], hosts[r] = buf[0], h
			ri, rf := faixa(N, size, r)
			linhas[r] = rf - ri
		}
		verifica(C, N)
		fmt.Printf("TEMPOS procs=%d total=%.6f geracao=%.6f distribuicao=%.6f calculo=%.6f coleta=%.6f\n",
			size, t4-t0, t1-t0, t2-t1, t3-t2, t4-t3)
		mn, mx := calc[0], calc[0]
		for r := 0; r < size; r++ {
			fmt.Printf("CALC rank=%d host=%s linhas=%d tempo=%.6f\n", r, hosts[r], linhas[r], calc[r])
			mn, mx = min(mn, calc[r]), max(mx, calc[r])
		}
		desb := 0.0
		if mn > 0 {
			desb = mx / mn
		}
		fmt.Printf("CALC_RESUMO min=%.6f max=%.6f desbalanceamento=%.4f\n", mn, mx, desb)
	} else {
		world.Send([]float64{tCalc}, 0, tagTempo)
		world.Send(host, 0, tagTempo)
	}
}
