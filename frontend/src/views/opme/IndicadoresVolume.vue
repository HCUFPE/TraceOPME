<template>
  <div>
    <!-- v18.70: o grupo que faltava. Camila (09/12/2026): "não tem o número
         total de procedimentos realizados nos indicadores. O número de
         solicitações de OPME..." Todos os 23 indicadores anteriores eram taxa,
         tempo ou valor — nenhum respondia "quantos foram?". -->
    <div class="cabecalho-pagina">
      <div>
        <h1>Volume e atividade</h1>
        <p>Quantos procedimentos, pedidos e peças passaram pelo serviço.
           Período de {{ f.dataBr(d.inicio) }} a {{ f.dataBr(d.fim) }}.</p>
      </div>
    </div>

    <AbasIndicadores :unidade="d.unidade" atual="volume" :inicio="d.inicio" :fim="d.fim" />
    <FiltroPeriodo base="/indicadores/volume" :inicio="d.inicio" :fim="d.fim" :unidade="d.unidade" :unidades="d.unidades" />

    <div class="grade-kpi">
      <KpiCartao v-for="(item, n) in d.indicadores" :key="n" :item="item" />
    </div>

    <div class="cartao">
      <h2>Agenda × realizado</h2>
      <p class="suave pequeno">
        Nem todo procedimento agendado consome OPME, e nem todo consumo estava na agenda.
        A diferença entre as duas barras é o que o cancelamento e o encaixe explicam.
      </p>
      <table class="tabela">
        <tbody>
          <tr><th>Agendados no período</th><td class="num"><strong>{{ valor('procedimentos_agendados') }}</strong></td></tr>
          <tr><th>Realizados com OPME</th><td class="num"><strong>{{ valor('procedimentos_realizados') }}</strong></td></tr>
          <tr><th>Peças utilizadas</th><td class="num">{{ valor('pecas_utilizadas') }}</td></tr>
          <tr><th>Peças dispensadas</th><td class="num">{{ valor('pecas_dispensadas') }}</td></tr>
          <tr><th>Peças devolvidas</th><td class="num">{{ valor('pecas_devolvidas') }}</td></tr>
        </tbody>
      </table>
      <p v-if="porProcedimento" class="suave pequeno" style="margin-top:.5rem">
        Média de <strong>{{ porProcedimento }}</strong> peça(s) utilizada(s) por procedimento realizado.
      </p>
    </div>

    <div class="cartao">
      <h2>Mês a mês</h2>
      <p class="suave pequeno">
        O pedido da sala ao lado do consumo: a demanda costuma subir antes do consumo,
        e é nela que dá para antecipar a compra.
      </p>
      <div v-if="d.mensal?.length" class="tabela-rolagem">
        <table>
          <thead><tr><th>Mês</th><th class="num">Procedimentos</th><th class="num">Peças</th>
                     <th class="num">Pedidos da sala</th></tr></thead>
          <tbody>
            <tr v-for="m in d.mensal" :key="m.mes">
              <td>{{ mesBr(m.mes) }}</td>
              <td class="num">{{ m.procedimentos }}</td>
              <td class="num">{{ m.pecas }}</td>
              <td class="num">{{ m.pedidos }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="vazio">Sem movimento nos últimos 12 meses.</p>
    </div>

    <div class="grade grade-2">
      <div class="cartao">
        <h2>Procedimentos por especialidade</h2>
        <BarrasIndicador v-if="d.por_especialidade?.length" :linhas="d.por_especialidade"
                         campo-rotulo="rotulo" campo-valor="cirurgias" />
        <p v-else class="vazio">Sem procedimentos no período.</p>
      </div>
      <div class="cartao">
        <h2>Procedimentos por sala</h2>
        <BarrasIndicador v-if="d.por_sala?.length" :linhas="d.por_sala"
                         campo-rotulo="rotulo" campo-valor="cirurgias" />
        <p v-else class="vazio">Sem procedimentos no período.</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import AbasIndicadores from '../../components/opme/indicadores/AbasIndicadores.vue';
import BarrasIndicador from '../../components/opme/indicadores/BarrasIndicador.vue';
import FiltroPeriodo from '../../components/opme/indicadores/FiltroPeriodo.vue';
import KpiCartao from '../../components/opme/indicadores/KpiCartao.vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();

const valor = (codigo: string) => {
  const i = (props.d.indicadores || []).find((x: any) => x.codigo === codigo);
  return i ? i.texto : '—';
};

const porProcedimento = computed(() => {
  const achar = (c: string) => (props.d.indicadores || []).find((x: any) => x.codigo === c)?.valor;
  const pecas = Number(achar('pecas_utilizadas') || 0);
  const proc = Number(achar('procedimentos_realizados') || 0);
  return proc > 0 ? (pecas / proc).toFixed(1).replace('.', ',') : '';
});

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
function mesBr(mes: string): string {
  const [ano, m] = String(mes || '').split('-');
  return m ? `${MESES[Number(m) - 1]}/${ano}` : mes;
}
</script>
