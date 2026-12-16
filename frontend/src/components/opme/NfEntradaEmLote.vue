<template>
  <div v-if="grupos.length" class="cartao lote-nf nao-imprimir">
    <h2 style="margin-top:0">Entrada em lote</h2>
    <p class="suave pequeno" style="margin-top:0">
      Esta nota traz o mesmo produto em várias linhas — uma por lote. O código AGHU, o
      fornecedor e a marca são os mesmos em todas: preencha uma vez e dê entrada em todas de
      uma vez. O lote, a validade e a quantidade continuam sendo os de cada linha, vindos da
      própria nota.
    </p>

    <details v-for="(g, n) in grupos" :key="n" class="grupo-lote">
      <summary>
        <strong>{{ g.xProd }}</strong>
        <span class="pequeno suave">
          {{ g.linhas }} linhas · {{ g.unidades }} unidade(s)
          <template v-if="g.ids_a_digitar.length"> · {{ g.ids_a_digitar.length }} sem lote ou validade na nota</template>
        </span>
      </summary>

      <p v-if="!g.ids_prontos.length" class="aviso" style="margin:.6rem 0">
        Nenhuma linha deste produto tem lote e validade na nota. Como não dá para adivinhar
        lote, estas precisam ser recebidas uma a uma, abaixo.
      </p>

      <form v-else method="post" :action="`/almoxarifado/nf/${chave}/receber-lote`"
            :data-confirmar="`Dar entrada em ${g.ids_prontos.length} linha(s) e ${g.unidades_prontas} unidade(s) de ${g.xProd}?`">
        <input v-for="id in g.ids_prontos" :key="id" type="hidden" name="ids" :value="id">
        <div class="grade grade-3">
          <div class="campo">
            <label>Código AGHU <span class="obrigatorio">*</span></label>
            <input type="text" name="codigo_aghu" inputmode="numeric" required
                   :list="`aghu-${n}`" autocomplete="off">
          </div>
          <div class="campo">
            <label>Fornecedor</label>
            <input type="text" name="fornecedor" :defaultValue="nota.fornecedor">
          </div>
          <div class="campo">
            <label>Marca / fabricante <span class="obrigatorio">*</span></label>
            <input type="text" name="marca_fabricante" required>
          </div>
        </div>
        <div class="grade grade-3">
          <div class="campo">
            <label>Classificação</label>
            <select name="tipo_entrada">
              <option v-for="(nome, codigo) in tipos" :key="codigo" :value="codigo">{{ nome }}</option>
            </select>
          </div>
          <div class="campo">
            <label>Código de barras<template v-if="g.cEAN"> (da nota)</template></label>
            <input type="text" name="codigo_barras" :defaultValue="g.cEAN || ''" :disabled="!!g.cEAN"
                   placeholder="bipe a embalagem">
          </div>
          <div class="campo" style="justify-content:flex-end">
            <label class="marcar">
              <input type="checkbox" name="sem_codigo_barras" value="1" :disabled="!!g.cEAN">
              item sem código de barras (gera etiqueta QR)
            </label>
          </div>
        </div>

        <p class="pequeno suave" style="margin:.4rem 0 .8rem">
          Entram <strong>{{ g.ids_prontos.length }}</strong> linha(s),
          <strong>{{ g.unidades_prontas }}</strong> unidade(s) —
          lotes {{ (g.lotes || []).slice(0, 6).join(', ') }}<template v-if="(g.lotes || []).length > 6">
            e mais {{ g.lotes.length - 6 }}</template>.
          <template v-if="g.ids_a_digitar.length">
            As outras {{ g.ids_a_digitar.length }} ficam para a entrada linha a linha.
          </template>
        </p>
        <button class="botao">Dar entrada nas {{ g.ids_prontos.length }} linhas</button>
      </form>
    </details>
  </div>
</template>

<script setup lang="ts">
// v18.64 — a NF traz uma linha por LOTE, e o cadastro é do PRODUTO.
//
// Camila (03/12/2026): "ao lançar uma nota fiscal bem grande com 32 produtos,
// todos eles eram um mesmo produto. foi preciso colocar o código aghu e
// fornecedor um a um. teria como escolher que de x a y itens é um mesmo código
// e fornecedor e replicar essa informação para todos?"
//
// Em vez de pedir que ela escolha o intervalo "de x a y" (contar linha na tela
// é trabalho, e errar é fácil), o sistema junta sozinho as linhas do mesmo
// produto — mesma descrição e mesmo cEAN. Ela confere o grupo, preenche uma
// vez e dá entrada em todas. O que NÃO é do produto — lote, validade e
// quantidade — continua vindo de cada linha da nota.
defineProps<{ grupos: any[]; chave: string; nota: any; tipos: Record<string, string> }>();
</script>

<style scoped>
.lote-nf { border-left: 4px solid #0f766e; }
.grupo-lote { border-top: 1px solid var(--borda, #e3e8ee); padding: .6rem 0; }
.grupo-lote summary { cursor: pointer; display: flex; flex-direction: column; gap: .15rem; }
.grupo-lote[open] summary { margin-bottom: .6rem; }
.marcar { display: flex; align-items: center; gap: .4rem; font-size: .88rem; }
.obrigatorio { color: #b91c1c; }
</style>
