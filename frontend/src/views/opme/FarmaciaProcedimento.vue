<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Procedimento — prontuário {{ at.prontuario }}</h1>
        <p><strong>{{ d.descricao }}</strong><template v-if="at.paciente"> · {{ at.paciente }}</template></p>
        <p v-if="d.finalizado" class="pequeno">Materiais utilizados finalizados pela sala em
          {{ f.dataHoraBr(at.uso_finalizado_em) }} por {{ at.uso_finalizado_por }}.</p>
      </div>
      <div class="acoes">
        <!-- v18.67: a folha de separação some junto com a solicitação em aberto.
             A farmácia precisa dela depois também (reimprimir, anexar, conferir). -->
        <a v-if="d.solicitacao?.existe" class="botao secundario"
           :href="`/farmacia/atendimento/${at.id_atendimento}/solicitacao/imprimir`">Imprimir pedido</a>
        <!-- v18.68: o que a farmácia entregou, com pedido ou sem. -->
        <a class="botao secundario"
           :href="`/farmacia/atendimento/${at.id_atendimento}/dispensado/imprimir`">Imprimir dispensado</a>
        <a class="botao secundario" href="/farmacia/procedimentos-a-concluir">Voltar</a>
      </div>
    </div>

    <div v-if="at.status === 'encerrado'" class="aviso sucesso">Procedimento encerrado em {{ f.dataHoraBr(at.encerrado_em) }} por {{ at.encerrado_por }}.</div>
    <div v-else-if="!d.finalizado" class="aviso info">A sala ainda não finalizou os materiais utilizados deste procedimento.</div>
    <div v-else-if="d.devolucao" class="aviso alerta">A lista de não utilizados está aguardando a sua ciência.
      <a class="botao pequeno" :href="`/devolucoes/${d.devolucao.id_devolucao}`">Conferir e dar ciência</a></div>

    <div v-if="at.status === 'aberto' && d.finalizado && !d.devolucao" class="cartao"
         :style="`border-left:5px solid var(--${d.pendencias.total ? 'vermelho' : 'verde'})`">
      <template v-if="d.pendencias.total">
        <h2>Não voltou para a farmácia ({{ d.pendencias.total }})</h2>
        <p class="pequeno suave">A sala foi avisada para conferir. Se ela bipar o uso no paciente, o item sai daqui
          sozinho. Se o material chegou de volta, marque “Recebi de volta”.</p>
        <div class="tabela-rolagem"><table>
          <thead><tr><th>AGHU</th><th>Material</th><th>Lote</th><th>Validade</th><th></th></tr></thead>
          <tbody>
            <tr v-for="i in d.pendencias.itens" :key="i.id_unidade"><td class="mono pequeno">{{ i.codigo_aghu || '—' }}</td><td>{{ i.descritivo_hospital || i.xProd }}</td>
              <td class="mono">{{ i.nLote || '—' }}</td><td class="pequeno">{{ f.dataBr(i.dVal) || '—' }}</td>
              <td><form method="post" :action="`/farmacia/procedimento/${at.id_atendimento}/receber`" style="margin:0">
                <input type="hidden" name="id_unidade" :value="i.id_unidade">
                <button class="botao pequeno">Recebi de volta</button></form></td></tr>
            <tr v-for="c in d.pendencias.caixas" :key="c.id_caixa"><td>—</td><td><strong>Caixa <span class="mono">{{ c.id_caixa }}</span></strong> {{ c.nome }} — {{ c.qtd }} item(ns)</td>
              <td>—</td><td>—</td>
              <td><form method="post" :action="`/farmacia/procedimento/${at.id_atendimento}/receber`" style="margin:0">
                <input type="hidden" name="id_caixa" :value="c.id_caixa">
                <button class="botao pequeno">Recebi a caixa</button></form></td></tr>
          </tbody>
        </table></div>

        <!-- v18.65: a mesma peça pode ter sido bipada no uso por engano, quando a
             farmácia dispensou uma e a sala bipou outra do mesmo material. A troca
             existe desde a v18.37, mas só aparecia na tela da sala. -->
        <p v-if="d.usos_a_corrigir" class="aviso alerta" style="margin:.8rem 0 0">
          <strong>{{ d.usos_a_corrigir }} uso(s) registrado(s) sem dispensação</strong> têm peça do mesmo
          material parada na sala — pode ser o bipe tendo pego a unidade errada. A troca é feita na sala, em
          <a :href="`/sala-procedimento/correcao-uso?atendimento=${at.id_atendimento}`">Corrigir peça do uso</a>.
        </p>

        <!-- Pista, não conclusão: material que circula entre pacientes da mesma sala
             o sistema sinaliza e não resolve (decisão da Camila, 04/12/2026). -->
        <div v-if="d.pistas?.length" class="cartao pista">
          <strong class="pequeno">Onde este material pode ter ido parar</strong>
          <p class="pequeno suave" style="margin:.1rem 0 .5rem">O mesmo material foi usado em outro prontuário
            desta sala, hoje. Não dá para o sistema afirmar que é a mesma peça — é a pista para perguntar à sala.</p>
          <ul class="pequeno" style="margin:0;padding-left:1.1rem">
            <li v-for="p in d.pistas" :key="p.id_unidade">
              <span class="mono">{{ p.codigo_aghu }}</span> lote {{ p.nLote || '—' }} →
              usado em
              <template v-for="(u, i) in p.usos_na_sala" :key="u.id_atendimento">
                <template v-if="i"> · </template>
                <strong>{{ u.prontuario }}</strong><template v-if="u.nLote"> (lote {{ u.nLote }})</template>
              </template>
            </li>
          </ul>
        </div>
      </template>
      <template v-else>
        <h2>Tudo certo</h2>
        <p class="pequeno suave">Nada pendente: tudo foi usado no paciente ou voltou para a farmácia.</p>
      </template>
      <form method="post" :action="`/farmacia/procedimento/${at.id_atendimento}/concluir`" style="margin-top:1rem"
            data-confirmar="Concluir este procedimento? Depois disso, só a supervisão reabre.">
        <button class="botao" :disabled="!!d.pendencias.total" :title="d.pendencias.total ? 'Resolva o que não voltou primeiro' : ''">Concluir procedimento</button>
      </form>
    </div>

    <ContaPorMaterial :conta="d.conta" :id-atendimento="at.id_atendimento" />

    <!-- v18.65: existe desde a v18.34, mas só na tela da sala. A farmácia é quem
         fica com a pendência na mão e precisa ver isto. -->
    <div v-if="d.usados_em_outro?.length" class="cartao" style="border-left:5px solid var(--amarelo, #d79a00)">
      <h2>{{ d.usados_em_outro.length }} material(is) usado(s) em outro prontuário</h2>
      <p class="pequeno suave" style="margin:.1rem 0 .6rem">Foram dispensados para este paciente e a sala
        registrou o uso em outro prontuário. Ficam aqui para a conferência do que a farmácia entregou.</p>
      <div class="tabela-rolagem"><table>
        <thead><tr><th>AGHU</th><th>Material</th><th>Lote</th><th>Usado em</th></tr></thead>
        <tbody>
          <tr v-for="m in d.usados_em_outro" :key="m.id_unidade">
            <td class="mono pequeno">{{ m.codigo_aghu || '—' }}</td>
            <td>{{ m.descritivo_hospital || m.xProd }}</td>
            <td class="mono">{{ m.nLote || '—' }}</td>
            <td class="pequeno">prontuário {{ m.prontuario_destino || '—' }}</td>
          </tr>
        </tbody>
      </table></div>
    </div>

    <div class="cartao">
      <h2>Usados no paciente ({{ d.usados.length }})</h2>
      <div v-if="d.usados.length" class="tabela-rolagem"><table>
        <thead><tr><th>AGHU</th><th>Material</th><th>Lote</th><th>Validade</th></tr></thead>
        <tbody>
          <tr v-for="m in d.usados" :key="m.id_unidade"><td class="mono pequeno">{{ m.codigo_aghu || '—' }}</td><td>{{ m.descritivo_hospital || m.xProd }}</td>
            <td class="mono">{{ m.nLote || '—' }}</td><td class="pequeno">{{ f.dataBr(m.dVal) || '—' }}</td></tr>
        </tbody>
      </table></div>
      <p v-else class="vazio">Nenhum material usado.</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import ContaPorMaterial from '../../components/opme/ContaPorMaterial.vue';
import { computed } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();
const at = computed(() => props.d.atendimento);
</script>

<style scoped>
/* v18.65: pista do material que circulou na sala — informativa, sem ação */
.pista { margin: .8rem 0 0; background: #fffdf5; border-left: 4px solid var(--amarelo, #d79a00); }
.pista ul { list-style: disc; }
.pista li { margin: .15rem 0; }
</style>
