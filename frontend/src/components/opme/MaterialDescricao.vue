<template>
  <span class="material-descricao">
    <span class="material-principal">{{ principal || '—' }}</span>
    <span v-if="secundaria" class="material-nf" title="Descrição da nota fiscal">{{ secundaria }}</span>
  </span>
</template>

<script setup lang="ts">
// v18.63 — as DUAS descrições do material, uma sobre a outra.
//
// Camila (03/12/2026): "eu informo o código AGHU e também tem o nome dele pelo
// hospital. Eu preciso que a descrição a partir do AGHU seja o texto primário e
// a descrição da NF seja o texto secundário. Mas os dois precisariam aparecer.
// Porque na descrição pela NF mostra o tamanho do material, enquanto do AGHU só
// mostra as possíveis dimensões daquele material."
//
// É a mesma tensão que a v18.11.5 já tinha visto no consignado: o descritivo do
// AGHU diz "BALAO 2,25MM A 4,5MM" e o da nota diz qual balão chegou. As telas
// escolhiam UM dos dois e o outro sumia. Agora o do AGHU manda — é por ele que
// o material é requisitado e conferido — e o da nota vem logo abaixo, menor,
// porque é ele que diz o tamanho que está na mão.
//
// Quando não há descritivo do AGHU (material ainda sem código), o da nota sobe
// para a primeira linha: melhor uma descrição do que um traço. E quando os dois
// dizem a mesma coisa, só uma linha aparece — repetir não ajuda ninguém.
import { computed } from 'vue';

const props = defineProps<{
  /** Descritivo do hospital, vindo do código AGHU. */
  aghu?: string | null;
  /** Descrição da nota fiscal (xProd). */
  nf?: string | null;
}>();

const limpo = (v?: string | null) => String(v ?? '').trim();
/** Para comparar: sem acento, sem pontuação e sem espaço repetido. */
const chave = (v?: string | null) =>
  limpo(v).toUpperCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
    .replace(/[^A-Z0-9]+/g, ' ').trim();

const principal = computed(() => limpo(props.aghu) || limpo(props.nf));
const secundaria = computed(() => {
  const nf = limpo(props.nf);
  if (!nf || !limpo(props.aghu)) return '';          // sem AGHU, a NF já é a principal
  return chave(nf) === chave(props.aghu) ? '' : nf;  // iguais: uma linha basta
});
</script>

<style>
.material-descricao { display: block; min-width: 0; }
.material-principal { display: block; }
.material-nf {
  display: block; font-size: .82em; opacity: .72; line-height: 1.25;
  overflow-wrap: anywhere;
}
</style>
