<template>
  <!-- v18.48: a tela de UMA dispensa para outros serviços.
       Camila (25/11/2026): "nessa tabela ter um botão para abrir a dispensa e
       aí ter as opções de ajustar, cancelar e imprimir."
       Até aqui essas opções só existiam no quadro da tela de bipagem, e só
       para a dispensa aberta pela própria pessoa. Aqui qualquer dispensa do
       estoque se abre pelo histórico. -->
  <div class="pagina">
    <p class="migalhas">
      <a :href="d.base">{{ d.base_modulo === 'almoxarifado' ? 'Almoxarifado' : 'Farmácia' }}</a>
      › <a :href="`${d.base}/saidas-outros`">Saídas para outros serviços</a>
      › Dispensa {{ dis.id_dispensa }}
    </p>

    <div class="cab-pagina">
      <h1>Dispensa {{ dis.id_dispensa }}
        <span v-if="dis.status === 'aberta'" class="etiqueta amarelo">em andamento</span>
        <span v-else-if="dis.status === 'finalizada'" class="etiqueta verde">finalizada</span>
        <span v-else class="etiqueta cinza">cancelada</span>
      </h1>
      <!-- v18.48.1: link normal. Com data-baixar o clique ia para o download
           autenticado, e este endereço devolve uma TELA, não um arquivo — o
           botão não fazia nada. A folha tem o próprio botão de imprimir. -->
      <a v-if="dis.qtd_itens" class="botao secundario"
         :href="`${d.base}/dispensa/${dis.id_dispensa}/imprimir`">Imprimir</a>
      <form v-if="dis.pode_finalizar" method="post"
            :action="`${d.base}/dispensa/${dis.id_dispensa}/finalizar`" style="display:inline">
        <input type="hidden" name="voltar" :value="aqui">
        <button class="botao">Finalizar dispensação</button>
      </form>
    </div>

    <div class="cartao" style="margin:.6rem 0 1rem">
      <p style="margin:0">
        Destino: <strong>{{ dis.destino || '—' }}</strong> ·
        saiu do estoque: {{ dis.origem_rotulo }} ·
        {{ dis.qtd_itens }} item(ns)
        <template v-if="dis.qtd_devolvidos"> · {{ dis.qtd_devolvidos }} já voltaram ao estoque</template>
      </p>
      <p class="pequeno suave" style="margin:.25rem 0 0">
        Aberta por {{ dis.aberta_por }} em {{ f.dataHoraBr(dis.aberta_em) }}
        <template v-if="dis.finalizada_em">
          · finalizada por {{ dis.finalizada_por }} em {{ f.dataHoraBr(dis.finalizada_em) }}</template>
      </p>
      <p v-if="dis.observacao" class="pequeno" style="margin:.25rem 0 0">
        <strong>Observação:</strong> {{ dis.observacao }}</p>
      <p v-if="dis.status === 'cancelada'" class="aviso" style="margin:.5rem 0 0">
        Cancelada por {{ dis.cancelada_por }} em {{ f.dataHoraBr(dis.cancelada_em) }} —
        {{ dis.motivo_cancelamento }}. O que estava fora voltou para o estoque.
      </p>
    </div>

    <!-- AJUSTAR: tirar um item que entrou por engano, ou reabrir para bipar mais. -->
    <h3 style="margin:.2rem 0 .4rem">Itens desta dispensa</h3>
    <p v-if="!dis.itens?.length" class="vazio">Nenhum item bipado nesta dispensa.</p>
    <table v-else class="tabela">
      <thead>
        <tr>
          <th>Material</th><th>Lote / validade</th><th>Série</th>
          <th>Bipado</th><th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="i in dis.itens" :key="i.id_item">
          <td><a :href="`/consultas/item/${i.id_unidade}`">{{ i.material }}</a>
            <br><span class="pequeno suave">AGHU {{ i.codigo_aghu || '—' }}</span></td>
          <td class="mono pequeno">{{ i.nLote || '—' }}<br><span class="suave">{{ i.validade_br || '—' }}</span></td>
          <td class="mono pequeno">{{ i.numero_serie || '—' }}</td>
          <td class="pequeno suave">{{ f.dataHoraBr(i.bipado_em) }}<br>{{ i.bipado_por }}
            <br><span v-if="i.voltou" class="etiqueta cinza">já voltou ao estoque</span></td>
          <td>
            <form v-if="dis.pode_retirar_item" method="post"
                  :action="`${d.base}/dispensa/${dis.id_dispensa}/retirar-item`"
                  class="linha-botoes" style="align-items:center"
                  data-confirmar="Retirar este item da dispensa? Ele volta para o estoque de onde saiu.">
              <input type="hidden" name="id_unidade" :value="i.id_unidade">
              <input type="hidden" name="voltar" :value="aqui">
              <input type="text" name="motivo" placeholder="motivo (se quiser)" style="width:11rem">
              <button class="botao secundario pequeno">Retirar</button>
            </form>
          </td>
        </tr>
      </tbody>
    </table>

    <div class="cartao" style="margin-top:1rem">
      <h3 style="margin:0 0 .5rem">Ajustar esta dispensa</h3>

      <details v-if="dis.pode_reabrir">
        <summary style="cursor:pointer"><strong>Adicionar item nesta dispensa</strong>
          — ela volta a aceitar bipagem</summary>
        <form method="post" :action="`${d.base}/dispensa/${dis.id_dispensa}/reabrir`"
              style="margin-top:.5rem;display:flex;gap:.5rem;flex-wrap:wrap;align-items:center">
          <input type="hidden" name="voltar" :value="`/bipagem/${d.operacao}`">
          <input type="text" name="motivo" required minlength="5" style="flex:1 1 20rem"
                 placeholder="motivo (ex.: faltou bipar um item)">
          <button class="botao secundario">Reabrir e ir para a bipagem</button>
        </form>
        <p class="pequeno suave" style="margin:.4rem 0 0">
          Você só pode ter uma dispensa aberta por vez neste estoque.</p>
      </details>

      <p v-if="dis.status === 'aberta'" class="pequeno suave" style="margin:.2rem 0">
        Esta dispensa está em andamento: volte para a
        <a :href="`/bipagem/${d.operacao}`">tela de bipagem</a> para incluir mais itens.</p>

      <details v-if="dis.pode_cancelar" style="margin-top:.6rem">
        <summary style="cursor:pointer"><strong>Cancelar esta dispensa</strong></summary>
        <form method="post" :action="`${d.base}/dispensa/${dis.id_dispensa}/cancelar`"
              style="margin-top:.5rem;display:flex;gap:.5rem;flex-wrap:wrap;align-items:center"
              data-confirmar="Cancelar a dispensa? Tudo o que ainda está fora volta para o estoque.">
          <input type="hidden" name="voltar" :value="aqui">
          <input type="text" name="motivo" required minlength="5" style="flex:1 1 20rem"
                 placeholder="motivo (ex.: o setor desistiu do material)">
          <button class="botao secundario">Cancelar dispensa</button>
        </form>
        <p class="pequeno suave" style="margin:.4rem 0 0">
          Tudo o que ainda está fora volta para o estoque de onde saiu.</p>
      </details>

      <p v-if="dis.status === 'cancelada'" class="pequeno suave" style="margin:0">
        Dispensa cancelada — não há mais o que ajustar aqui. Para dispensar de novo,
        abra uma nova pela <a :href="`/bipagem/${d.operacao}`">tela de bipagem</a>.</p>
    </div>

    <p style="margin-top:1rem">
      <a class="botao secundario" :href="`${d.base}/saidas-outros`">Voltar para as saídas</a>
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();
const dis = computed(() => props.d.dispensa || {});
const aqui = computed(() => `${props.d.base}/dispensa/${dis.value.id_dispensa}`);
</script>

<style scoped>
.cab-pagina { display: flex; align-items: center; gap: 1rem; flex-wrap: wrap; }
.cab-pagina h1 { flex: 1 1 auto; margin: 0; }
</style>
