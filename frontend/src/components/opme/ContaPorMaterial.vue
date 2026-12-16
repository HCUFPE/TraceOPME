<!--
  v18.66 — a conferência que a farmácia fazia à mão, feita pelo sistema.

  Camila (04/12/2026): "estou tendo muitos problemas de conferência do que
  realmente está sendo utilizado e voltado para a sala."

  Por MATERIAL, não por peça: saiu da farmácia, usado no paciente, voltando,
  parado na sala. As linhas que contam uma história torta vêm primeiro e
  destacadas — é o que se olha antes de concluir, não no dia seguinte.
-->
<template>
  <div v-if="linhas.length" class="cartao conta">
    <h2>Conferência por material</h2>
    <p class="pequeno suave" style="margin:.1rem 0 .7rem">
      O que a farmácia mandou, o que a sala usou e o que está voltando. As linhas com
      <strong>atenção</strong> vêm primeiro: não quer dizer que está errado, quer dizer que vale conferir
      antes de concluir.
    </p>

    <div class="tabela-rolagem"><table>
      <thead>
        <tr>
          <th>AGHU</th><th>Material</th>
          <th class="num">Saiu</th><th class="num">Usado</th><th class="num">Volta</th>
          <th class="num">Na sala</th><th>Situação</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="c in linhas" :key="c.codigo_aghu + c.material" :class="{ atencao: !c.confere }">
          <td class="mono pequeno">{{ c.codigo_aghu }}</td>
          <td>{{ c.material }}</td>
          <td class="num">{{ c.saiu }}</td>
          <td class="num">{{ c.usado }}<span v-if="c.extra" class="pequeno suave"> ({{ c.extra }} extra)</span></td>
          <td class="num">{{ c.volta }}</td>
          <td class="num">{{ c.na_sala }}</td>
          <td class="pequeno">
            <template v-if="c.troca">
              <span class="etiqueta vermelho">conferir</span>
              a farmácia mandou {{ c.saiu }}, a sala usou outra peça do mesmo material
            </template>
            <template v-else-if="c.sem_destino">
              <span class="etiqueta vermelho">conferir</span>
              {{ c.na_sala }} peça(s) parada(s) na sala, sem uso nem devolução
            </template>
            <template v-else><span class="etiqueta verde">ok</span></template>
          </td>
        </tr>
      </tbody>
    </table></div>

    <p v-if="aConferir" class="aviso alerta" style="margin:.8rem 0 0">
      <strong>{{ aConferir }} material(is) para conferir.</strong>
      Quando a peça usada não é a que a farmácia mandou, quem corrige é a sala, em
      <a :href="`/sala-procedimento/correcao-uso?atendimento=${idAtendimento}`">Corrigir peça do uso</a> —
      a troca põe cada peça no lugar certo e nada é apagado.
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = defineProps<{ conta: any[]; idAtendimento: string }>();
const linhas = computed(() => props.conta || []);
const aConferir = computed(() => linhas.value.filter((c: any) => !c.confere).length);
</script>

<style scoped>
.conta .num { text-align: right; white-space: nowrap; }
.conta tr.atencao { background: #fff6f5; }
.conta tr.atencao td { border-top: 1px solid #f0c5c0; border-bottom: 1px solid #f0c5c0; }
.conta tr.atencao td:first-child { box-shadow: inset 4px 0 0 var(--vermelho, #c0392b); }
</style>
