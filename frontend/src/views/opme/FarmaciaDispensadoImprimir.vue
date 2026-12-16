<template>
  <div class="folha">
    <!-- v18.68: a folha do que a FARMÁCIA entregou, que não é a mesma coisa que
         a folha do pedido: entra o que foi mandado sem pedido e some o que foi
         pedido e não tinha. Camila (09/12/2026): "hoje só dá para imprimir
         quando a solicitação for atendida". Esta não depende de pedido nenhum. -->
    <div class="cabecalho-pagina sem-imprimir">
      <div>
        <h1>Material dispensado para a sala</h1>
        <p>Tudo que a farmácia entregou neste procedimento — do pedido e fora dele.</p>
      </div>
      <div class="acoes">
        <button class="botao" @click="imprimir">Imprimir</button>
        <a class="botao secundario" :href="`/farmacia/procedimento/${at.id_atendimento}`">Voltar</a>
      </div>
    </div>

    <div class="cartao papel">
      <div class="topo">
        <div>
          <h2>Material dispensado — prontuário {{ at.prontuario }}</h2>
          <p class="pequeno" style="margin:.15rem 0 0">{{ at.paciente || 'Paciente não informado' }}</p>
          <p class="pequeno suave" style="margin:.15rem 0 0">
            {{ f.rotuloUnidade(at.unidade) }} — Sala {{ at.sala }} ·
            {{ f.especialidade(at.especialidade) }} ·
            {{ f.dataBr(at.data_procedimento) }}<template v-if="at.hora_inicio"> às {{ at.hora_inicio }}</template>
          </p>
        </div>
        <div class="pequeno suave direita">
          Impresso em {{ d.impresso_em }}<br>
          {{ folha.total }} peça(s) · {{ folha.do_pedido.length }} do pedido ·
          {{ folha.fora_do_pedido.length }} sem pedido
        </div>
      </div>

      <table v-if="folha.itens.length" class="lista">
        <thead>
          <tr>
            <th style="width:2.2rem">✓</th>
            <th style="width:5rem">AGHU</th>
            <th>Material</th>
            <th style="width:7rem">Lote</th>
            <th style="width:5.5rem">Validade</th>
            <th style="width:7.5rem">Origem</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(i, n) in folha.itens" :key="i.id_item">
            <tr v-if="n === 0 || folha.itens[n - 1].do_pedido !== i.do_pedido" class="faixa">
              <td colspan="6">{{ i.do_pedido ? 'Do pedido da sala' : 'Enviado sem pedido' }}</td>
            </tr>
            <tr>
              <td class="quadro"><span class="caixinha"></span></td>
              <td class="mono pequeno">{{ i.codigo_aghu || '—' }}</td>
              <td>{{ i.descritivo_hospital || i.xProd }}</td>
              <td class="mono pequeno">{{ i.nLote || '—' }}</td>
              <td class="centro pequeno">{{ f.dataBr(i.dVal) || '—' }}</td>
              <td class="pequeno">{{ i.origem_rotulo }}</td>
            </tr>
          </template>
        </tbody>
      </table>
      <p v-else class="vazio">A farmácia ainda não dispensou material para este procedimento.</p>

      <template v-if="folha.caixa?.length">
        <h3 class="secao">Caixa padrão (por quantidade)</h3>
        <table class="lista">
          <thead><tr><th style="width:5rem">AGHU</th><th>Material</th><th style="width:4rem">Qtd.</th></tr></thead>
          <tbody>
            <tr v-for="l in folha.caixa" :key="l.id_item">
              <td class="mono pequeno">{{ l.codigo_aghu }}</td>
              <td>{{ l.descricao }}</td>
              <td class="centro"><strong>{{ l.quantidade }}</strong></td>
            </tr>
          </tbody>
        </table>
      </template>

      <div class="assinaturas">
        <div>Dispensado por: ________________________ &nbsp; Hora: _________</div>
        <div>Recebido na sala por: ___________________ &nbsp; Hora: _________</div>
      </div>
      <p class="pequeno suave rodape">
        O registro vale pela bipagem. Esta folha é a conferência do que saiu da farmácia.
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();
const at = computed(() => props.d.atendimento || {});
const folha = computed(() => props.d.folha || { itens: [], do_pedido: [], fora_do_pedido: [], caixa: [], total: 0 });

function imprimir() {
  window.print();
}
</script>

<style scoped>
.papel { background: #fff; color: #111; }
.topo { display: flex; justify-content: space-between; gap: 1rem; flex-wrap: wrap;
        border-bottom: 2px solid #111; padding-bottom: .5rem; margin-bottom: .6rem; }
.topo h2 { margin: 0; }
.direita { text-align: right; }
.lista { width: 100%; border-collapse: collapse; }
.lista th, .lista td { border: 1px solid #999; padding: .35rem .4rem; vertical-align: top; text-align: left; }
.lista th { background: #f1f1f1; }
.lista td.centro, .lista th.centro { text-align: center; }
.faixa td { background: #ebebeb; font-weight: 600; }
.quadro { text-align: center; }
.caixinha { display: inline-block; width: 1rem; height: 1rem; border: 1.5px solid #333; border-radius: 2px; }
.secao { margin: 1rem 0 .3rem; font-size: 1rem; }
.assinaturas { margin-top: 1.4rem; display: grid; gap: .9rem; }
.rodape { margin-top: .8rem; }

@page { size: A4 portrait; margin: 12mm; }
@media print {
  .sem-imprimir { display: none !important; }
  .folha { width: 100%; max-width: none; margin: 0; padding: 0; }
  .papel { border: 0; box-shadow: none; padding: 0; }
  .lista { font-size: 11pt; }
  .lista tr { page-break-inside: avoid; }
}
</style>
