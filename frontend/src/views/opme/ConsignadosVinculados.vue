<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>{{ d.titulo }}</h1>
        <p>{{ d.ajuda }}</p>
      </div>
      <div class="acoes">
        <a class="botao secundario" data-baixar :href="urlPdf">Baixar PDF</a>
        <a class="botao secundario" href="/consignados"> Voltar</a>
      </div>
    </div>

    <nav class="abas">
      <a v-for="t in abas" :key="t.id" :class="['aba', { ativa: d.aba === t.id }]"
         :href="`/consignados/vinculados?aba=${t.id}`">{{ t.rotulo }}</a>
    </nav>

    <form method="get" action="/consignados/vinculados" class="cartao">
      <input type="hidden" name="aba" :value="d.aba">
      <div class="filtros">
        <div class="campo"><label>De</label><input type="date" name="inicio" :defaultValue="d.inicio"></div>
        <div class="campo"><label>Até</label><input type="date" name="fim" :defaultValue="d.fim"></div>
        <div class="campo">
          <label>Fornecedor</label>
          <select name="fornecedor">
            <option value="" :selected="!d.fornecedor">todos</option>
            <option v-for="f in d.fornecedores" :key="f" :value="f" :selected="d.fornecedor === f">{{ f }}</option>
          </select>
        </div>
        <div v-if="d.aba !== 'com-nf'" class="campo">
          <label>Situação</label>
          <select name="situacao">
            <option value="" :selected="!d.situacao">todas</option>
            <option value="a_comunicar" :selected="d.situacao === 'a_comunicar'">falta comunicar</option>
            <option value="comunicado" :selected="d.situacao === 'comunicado'">comunicados, sem NF</option>
            <option value="nf_recebida" :selected="d.situacao === 'nf_recebida'">com NF recebida</option>
            <option value="cancelados" :selected="d.situacao === 'cancelados'">vínculos cancelados</option>
          </select>
        </div>
        <div class="campo" style="flex:1;min-width:200px">
          <label>Paciente, prontuário, AGHU, master, material ou NF</label>
          <input type="text" name="termo" :defaultValue="d.termo">
        </div>
        <button class="botao">Filtrar</button>
      </div>
    </form>

    <div v-if="!d.total" class="cartao">
      <p class="vazio">Nenhum material vinculado com esses filtros.</p>
    </div>

    <!-- Agrupado por paciente -->
    <template v-else-if="d.agrupar">
      <div v-for="g in d.grupos" :key="g.id_atendimento || g.prontuario" class="cartao">
        <div class="entre" style="flex-wrap:wrap;gap:.5rem;align-items:baseline">
          <h2 style="margin:0">{{ g.paciente }}</h2>
          <span class="suave pequeno">
            prontuário {{ g.prontuario || '—' }} · {{ g.unidade_rotulo }}<template v-if="g.sala"> — sala {{ g.sala }}</template>
            <template v-if="g.especialidade"> · {{ g.especialidade }}</template>
            <template v-if="g.data_procedimento"> · {{ f.dataBr(g.data_procedimento) }}</template>
            · {{ g.quantidade }} peça(s)
          </span>
        </div>
        <div class="tabela-rolagem" style="margin-top:.5rem">
          <table>
            <thead><tr><th>Cód. master</th><th>AGHU</th><th>Descrição</th><th>Lote</th>
                       <th>Validade</th><th class="num">Qtd.</th><th>Fornecedor</th>
                       <th>Empenho</th><th>Situação</th></tr></thead>
            <tbody>
              <tr v-for="v in g.itens" :key="v.id_vinculo">
                <td class="mono">{{ v.codigo_master || '—' }}</td>
                <td class="mono">{{ v.codigo_aghu || '—' }}</td>
                <td>{{ v.descricao_hc }}</td>
                <td class="mono">{{ v.nLote || '—' }}</td>
                <td>{{ f.dataBr(v.dVal) || '—' }}</td>
                <td class="num">1</td>
                <td class="pequeno">{{ v.fornecedor || '—' }}</td>
                <td class="pequeno mono">{{ v.numero_empenho || '—' }}</td>
                <td class="pequeno"><span :class="['etiqueta', cor(v)]">{{ v.rotulo_comunicacao }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <!-- Lista corrida -->
    <div v-else class="cartao">
      <p class="pequeno suave" style="margin:0 0 .5rem">{{ d.total }} material(is). A data é a do uso no paciente.</p>
      <div class="tabela-rolagem">
        <table>
          <thead><tr><th>Usado em</th><th>Paciente</th><th>Prontuário</th><th>Cód. master</th>
                     <th>AGHU</th><th>Descrição</th><th>Lote</th><th>Validade</th>
                     <th>Fornecedor</th><th>Empenho</th><th>Situação</th></tr></thead>
          <tbody>
            <tr v-for="v in d.itens" :key="v.id_vinculo">
              <td class="pequeno">{{ f.dataBr(String(v.data_vinculo).slice(0, 10)) }}</td>
              <td>{{ v.paciente || '—' }}<template v-if="v.sala"><br><span class="suave pequeno">sala {{ v.sala }}</span></template></td>
              <td>{{ v.prontuario || '—' }}</td>
              <td class="mono">{{ v.codigo_master || '—' }}</td>
              <td class="mono">{{ v.codigo_aghu || '—' }}</td>
              <td>{{ v.descricao_hc }}</td>
              <td class="mono">{{ v.nLote || '—' }}</td>
              <td>{{ f.dataBr(v.dVal) || '—' }}</td>
              <td class="pequeno">{{ v.fornecedor || '—' }}</td>
              <td class="pequeno mono">{{ v.numero_empenho || '—' }}</td>
              <td class="pequeno">
                <span :class="['etiqueta', cor(v)]">{{ v.rotulo_comunicacao }}</span>
                <template v-if="v.status !== 'ativo'"><br><span class="etiqueta cinza">cancelado</span></template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();

const abas = [
  { id: 'por-paciente', rotulo: 'Por paciente' },
  { id: 'todos', rotulo: 'Todos os vinculados' },
  { id: 'com-nf', rotulo: 'Com nota fiscal' },
];

function cor(v: any) {
  if (v.situacao_comunicacao === 'nf_recebida') return 'verde';
  return v.situacao_comunicacao === 'comunicado' ? 'azul' : 'amarelo';
}

const urlPdf = computed(() => {
  const p = new URLSearchParams({ aba: props.d.aba });
  for (const chave of ['situacao', 'inicio', 'fim', 'fornecedor', 'termo']) {
    if (props.d[chave]) p.set(chave, props.d[chave]);
  }
  return `/consignados/vinculados/pdf?${p.toString()}`;
});
</script>
