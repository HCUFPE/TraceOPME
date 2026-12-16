<template>
  <div class="folha">
    <!-- v18.44: folha da dispensa para outros procedimentos — o papel que vai
         com o material e volta assinado por quem recebeu. -->
    <div class="cabecalho-pagina sem-imprimir">
      <div>
        <h1>Dispensa para outros procedimentos</h1>
        <p>A lista do que saiu do estoque, para assinar e arquivar.</p>
      </div>
      <div class="acoes">
        <button class="botao" @click="imprimir">Imprimir</button>
        <a class="botao secundario" :href="`${d.base}/saidas-outros`">Voltar</a>
      </div>
    </div>

    <div class="cartao papel">
      <div class="topo">
        <div>
          <h2>Dispensa {{ dis.id_dispensa }}</h2>
          <p class="pequeno" style="margin:.15rem 0 0">
            Destino: <strong>{{ dis.destino || '—' }}</strong>
          </p>
          <p class="pequeno suave" style="margin:.15rem 0 0">
            Saiu do estoque: {{ dis.origem_rotulo }} ·
            aberta por {{ dis.aberta_por }} em {{ f.dataHoraBr(dis.aberta_em) }}
          </p>
          <p v-if="dis.finalizada_em" class="pequeno suave" style="margin:.15rem 0 0">
            Finalizada por {{ dis.finalizada_por }} em {{ f.dataHoraBr(dis.finalizada_em) }}
          </p>
        </div>
        <div class="pequeno suave direita">
          Impresso em {{ agora }}<br>
          {{ dis.qtd_itens }} item(ns)
          <div v-if="dis.status !== 'finalizada'" class="marca">
            {{ dis.status === 'cancelada' ? 'CANCELADA' : 'EM ANDAMENTO' }}
          </div>
        </div>
      </div>

      <p v-if="dis.status === 'cancelada'" class="observacao">
        <strong>Dispensa cancelada</strong> por {{ dis.cancelada_por }} em
        {{ f.dataHoraBr(dis.cancelada_em) }} — {{ dis.motivo_cancelamento }}
      </p>

      <table class="lista">
        <thead>
          <tr>
            <th class="centro">#</th>
            <th>Material</th>
            <th class="centro">AGHU</th>
            <th class="centro">Lote</th>
            <th class="centro">Validade</th>
            <th class="centro">Série</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(i, n) in dis.itens" :key="i.id_item" :class="{ voltou: i.voltou }">
            <td class="centro">{{ n + 1 }}</td>
            <td>{{ i.material }}
              <span v-if="i.voltou" class="pequeno"> — voltou ao estoque</span></td>
            <td class="centro mono">{{ i.codigo_aghu || '—' }}</td>
            <td class="centro mono">{{ i.nLote || '—' }}</td>
            <td class="centro">{{ i.validade_br || '—' }}</td>
            <td class="centro mono">{{ i.numero_serie || '—' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="!dis.itens?.length" class="vazio">Esta dispensa ainda não tem itens bipados.</p>

      <p v-if="dis.observacao" class="observacao">
        <strong>Observação:</strong> {{ dis.observacao }}
      </p>

      <div class="assinaturas">
        <div>Entregue por: _________________________ &nbsp; Hora: _________</div>
        <div>Recebido por: _________________________ &nbsp; Hora: _________</div>
        <div class="pequeno suave">Nome legível e setor de quem recebeu o material.</div>
      </div>
      <p class="pequeno suave rodape">
        O material saiu do estoque no momento da bipagem. O uso item a item não é
        acompanhado pelo TraceOPME nesta modalidade.
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();
const dis = computed(() => props.d.dispensa || {});
const agora = new Date().toLocaleString('pt-BR');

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
.marca { margin-top: .3rem; font-weight: 700; letter-spacing: .05em; border: 1.5px solid #111;
         padding: .1rem .3rem; display: inline-block; }
.lista { width: 100%; border-collapse: collapse; }
.lista th, .lista td { border: 1px solid #999; padding: .35rem .4rem; vertical-align: top; text-align: left; }
.lista th { background: #f1f1f1; }
.lista td.centro, .lista th.centro { text-align: center; }
.voltou { text-decoration: line-through; color: #666; }
.observacao { margin: .7rem 0 0; padding: .4rem .5rem; border-left: 3px solid #999; }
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
