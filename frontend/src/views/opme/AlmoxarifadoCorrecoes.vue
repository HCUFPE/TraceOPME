<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Corrigir cadastro</h1>
        <p v-if="d.farmacia">Corrige o cadastro do material que está no estoque da
          <strong>{{ d.farmacia }}</strong>. Toda alteração exige motivo e fica registrada no
          histórico do item.</p>
        <p v-else>Toda alteração exige motivo e fica registrada no histórico do item. Aqui também se corrige a
          quantidade e se exclui um item cadastrado por engano.</p>
      </div>
      <div class="acoes"><a class="botao secundario" :href="raiz">Voltar</a></div>
    </div>

    <form method="get" :action="`${raiz}/correcoes`" class="cartao">
      <input v-if="d.farmacia" type="hidden" name="farmacia" :value="d.farmacia">
      <div class="filtros">
        <div class="campo" style="flex:1">
          <label>Buscar por produto, código de barras, lote, fornecedor ou ID</label>
          <input type="text" name="busca" :defaultValue="d.busca" autofocus placeholder="pode bipar a etiqueta da embalagem">
        </div>
        <button class="botao">Buscar</button>
      </div>
    </form>

    <!-- v18.17: mostra o que foi lido da etiqueta bipada (e avisa quando o lote não bate) -->
    <p v-if="d.etiqueta && (d.etiqueta.gtin || d.etiqueta.lote)" class="pequeno suave" style="margin:-.4rem 0 1rem">
      Etiqueta lida:
      <template v-if="d.etiqueta.gtin">produto <strong class="mono">{{ d.etiqueta.gtin }}</strong></template>
      <template v-if="d.etiqueta.lote"><template v-if="d.etiqueta.gtin"> · </template>lote
        <strong class="mono">{{ d.etiqueta.lote_sem_interno || d.etiqueta.lote }}</strong></template>
      <template v-if="d.etiqueta.validade"> · validade {{ f.dataBr(d.etiqueta.validade) }}</template>
      <template v-if="d.etiqueta.serie"> · série <strong class="mono">{{ d.etiqueta.serie }}</strong></template>
      <!-- v18.58: o campo 91 da etiqueta numera a PEÇA, não o lote. Sem esta
           linha a tela mostrava "lote 5053071917824" e parecia que cada
           embalagem do mesmo lote era um lote diferente. -->
      <template v-if="d.etiqueta.lote_sem_interno"><br>
        A etiqueta traz <span class="mono">{{ d.etiqueta.lote }}</span>: o final é o número da peça
        (campo 91), que muda a cada unidade do mesmo lote.
      </template>
    </p>
    <p v-if="d.aviso_etiqueta" class="aviso" style="margin:0 0 1rem">{{ d.aviso_etiqueta }}</p>
    <p v-if="d.busca && !d.itens?.length && !d.grupos?.length" class="vazio">
      Nenhum item ativo encontrado para <strong>{{ d.busca }}</strong>. Tente o lote, o código AGHU ou parte do nome
      do produto — itens já utilizados ou baixados não aparecem aqui.</p>

    <template v-if="d.busca && d.grupos?.length">
      <CorrecaoGrupo v-for="(g, n) in d.grupos" :key="n" :g="g" :busca="d.busca" :tipos="d.tipos"
                     :base="raiz" :farmacia="d.farmacia || ''" :pode-excluir="d.pode_excluir !== false" />
      <details class="cartao">
        <summary style="cursor:pointer">
          <strong>Ou corrija uma unidade por vez</strong>
          <span class="suave pequeno"> — para o número de série, ou quando só uma está errada ({{ d.itens.length }} encontrada(s))</span>
        </summary>
        <div style="margin-top:1rem">
          <CorrecaoIndividual :itens="d.itens" :busca="d.busca" :tipos="d.tipos" :ids-em-grupo="idsEmGrupo"
                              :base="raiz" :farmacia="d.farmacia || ''" :pode-excluir="d.pode_excluir !== false" />
        </div>
      </details>
    </template>
    <CorrecaoIndividual v-else-if="d.busca" :itens="d.itens" :busca="d.busca" :tipos="d.tipos" :ids-em-grupo="idsEmGrupo"
                        :base="raiz" :farmacia="d.farmacia || ''" :pode-excluir="d.pode_excluir !== false" />
  </div>
</template>

<script setup lang="ts">
import { useFormatos } from '../../utils/formatos';
import CorrecaoGrupo from '../../components/opme/CorrecaoGrupo.vue';
import CorrecaoIndividual from '../../components/opme/CorrecaoIndividual.vue';

import { computed } from 'vue';

const props = defineProps<{ d: any }>();
// Unidades que fazem parte de um cadastro de várias: a quantidade se corrige no grupo.
const f = useFormatos();
const idsEmGrupo = computed<string[]>(() => (props.d.grupos || []).flatMap((g: any) => g.ids || []));
// v18.58: a mesma tela no almoxarifado e na farmácia.
const raiz = computed(() => props.d.base || '/almoxarifado');
</script>
