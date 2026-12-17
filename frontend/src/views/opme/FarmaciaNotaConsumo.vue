<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Nota de consumo e RM (AGHU)</h1>
        <p>Prontuários com material usado no dia e tudo o que foi bipado em cada paciente, por código AGHU e por lote.
           Os botões abrem o robô <strong>neste computador</strong> (janela preta + navegador):
           <strong>Nota de consumo</strong> — você abre a cirurgia (Materiais Consumidos) e ele inclui material e quantidade;
           <strong>Requisição de material (RM)</strong> — você abre a RM e vincula o paciente, ele inclui os materiais e, na
           efetivação, marca o <strong>lote</strong> usado. Quem grava/efetiva é você.</p>
      </div>
      <div class="acoes"><a class="botao secundario" href="/farmacia">Voltar</a></div>
    </div>

    <EscolhaUnidade :unidade-atual="d.unidade_atual" :unidades="d.unidades" />

    <form method="get" action="/farmacia/nota-consumo" class="cartao filtros-nc">
      <div><label>Data do procedimento</label><input type="date" name="data" :defaultValue="d.data"></div>
      <label class="marcar"><input type="checkbox" name="pendentes" value="1" :defaultChecked="d.pendentes"> só os com algo a lançar</label>
      <button class="botao">Pesquisar</button>
      <span class="pequeno suave">{{ d.atendimentos.length }} prontuário(s) · nota de consumo lançada em {{ d.total_lancadas }} · RM em {{ d.total_rm }}</span>
    </form>

    <p class="pequeno suave" style="margin:-.3rem 0 .8rem">
      Primeira vez neste computador? <a href="/farmacia/robo-aghu/instalador" @click.prevent="baixar('/farmacia/robo-aghu/instalador')">Baixar
      o instalador do robô</a> — o mesmo da NF; se já está instalado aqui, não precisa de novo. Extraia numa pasta fixa e dê dois
      cliques em <strong>instalar.bat</strong> (uma vez). Se o Windows bloquear o .bat: na barra de endereço da pasta digite
      <strong>cmd</strong>, ENTER, e depois <strong>py instalar.py</strong>.</p>
    <p v-if="msgRobo" :class="['aviso', erroRobo ? 'erro' : 'info']">{{ msgRobo }}</p>

    <!-- v18.64: vários pacientes de uma vez. No AGHU cada requisição é de UM
         atendimento, então o robô faz um atrás do outro, sem você voltar aqui. -->
    <div v-if="d.atendimentos.length" :class="['cartao', 'fila', marcados.length ? 'tem' : '']">
      <div class="fila-esq">
        <strong v-if="marcados.length">{{ marcados.length }} paciente(s) marcado(s)</strong>
        <strong v-else>Lançar vários de uma vez</strong>
        <span class="pequeno suave">Marque os pacientes e mande num link só: o robô abre o AGHU uma vez
          e faz um atrás do outro. Cada paciente continua com a <strong>sua</strong> requisição.</span>
      </div>
      <div class="fila-dir">
        <button type="button" class="link-botao" @click="marcarTodos(true)">marcar todos</button>
        <button type="button" class="link-botao" :disabled="!marcados.length" @click="marcarTodos(false)">limpar</button>
        <button v-for="doc in DOCS" :key="doc.tipo" type="button" class="botao pequeno"
                :disabled="!porLancar(doc.tipo).length || !!chamando" @click="lancarFila(doc.tipo)">
          {{ chamando === 'fila' + doc.tipo ? 'Abrindo…'
             : porLancar(doc.tipo).length ? `${doc.nome} · ${porLancar(doc.tipo).length} em fila`
             : doc.nome }}</button>
      </div>
    </div>

    <p v-if="!d.atendimentos.length" class="vazio cartao">Nenhum prontuário com material usado em {{ f.dataBr(d.data) }}
      <template v-if="d.unidade_atual"> na {{ f.rotuloUnidade(d.unidade_atual) }}</template>.</p>

    <div v-for="a in d.atendimentos" :key="a.id_atendimento" :class="['cartao', 'pac', marcas[a.id_atendimento] ? 'marcado' : '']">
      <div class="pac-topo">
        <label class="caixinha" :title="`Marcar ${a.prontuario} para lançar em fila`">
          <input type="checkbox" v-model="marcas[a.id_atendimento]"></label>
        <div class="pac-id">
          <strong class="nome">{{ a.paciente || 'Paciente' }}</strong>
          <span class="mono">Pront. {{ a.prontuario }}</span>
          <span class="pequeno suave">{{ f.rotuloUnidade(a.unidade) }} · sala {{ a.sala || '—' }} · {{ a.especialidade || '—' }}
            <template v-if="a.hora_inicio"> · {{ a.hora_inicio }}</template></span>
        </div>
        <div class="docs">
          <!-- v18.77 — Camila (13/12/2026): "não faz sentido fechar e abrir a
               página do AGHU para fazer as RMs". As requisições seguem
               separadas (é o AGHU que separa por natureza); o que sai do
               caminho é voltar aqui e refazer o login entre uma e outra.
               A nota de consumo fica fora, a pedido dela. -->
          <div v-if="rmsPendentes(a).length > 1" class="doc st-pendente" style="grid-column:1/-1">
            <div class="doc-cab">
              <strong>Todas as RMs em sequência</strong>
              <span class="etiqueta cinza">{{ rmsPendentes(a).length }} pendentes</span>
            </div>
            <span class="pequeno suave">
              O AGHU abre uma vez. Você grava cada requisição e o robô segue para a próxima:
              {{ rmsPendentes(a).map((x) => x.nome).join(' → ') }}.
            </span>
            <div class="doc-acoes">
              <button type="button" class="botao pequeno"
                      :disabled="chamando === a.id_atendimento + 'todas_rms'"
                      @click="lancar(a, 'todas_rms')">
                {{ chamando === a.id_atendimento + 'todas_rms' ? 'Abrindo…' : 'Lançar em sequência' }}
              </button>
            </div>
          </div>
          <div v-for="doc in DOCS" :key="doc.tipo" :class="['doc', 'st-' + (a[doc.tipo + '_status'] || 'pendente')]">
            <div class="doc-cab">
              <strong>{{ doc.nome }}</strong>
              <span :class="['etiqueta', a[doc.tipo + '_status'] === 'lancada' ? 'verde' : a[doc.tipo + '_status'] === 'em_lancamento' ? 'amarelo' : 'cinza']">
                {{ a[doc.tipo + '_rotulo'] }}</span>
            </div>
            <span v-if="a[doc.tipo + '_status'] === 'lancada'" class="pequeno suave">{{ f.dataHoraBr(a['aghu_' + doc.tipo + '_lancado_em']) }} · {{ a['aghu_' + doc.tipo + '_lancado_por'] }}</span>
            <span v-else-if="a[doc.tipo + '_status'] === 'em_lancamento'" class="pequeno suave">Robô chamado por {{ a['aghu_' + doc.tipo + '_iniciado_por'] }}.</span>
            <div class="doc-acoes">
              <button v-if="a[doc.tipo + '_status'] !== 'lancada'" type="button" class="botao pequeno" :disabled="chamando === a.id_atendimento + doc.tipo"
                      @click="lancar(a, doc.tipo)">
                {{ chamando === a.id_atendimento + doc.tipo ? 'Abrindo…' : a[doc.tipo + '_status'] === 'em_lancamento' ? 'Abrir o robô de novo' : 'Lançar no AGHU' }}</button>
              <form method="post" :action="`/farmacia/nota-consumo/${a.id_atendimento}/marcar`" style="margin:0">
                <input type="hidden" name="data" :value="d.data"><input type="hidden" name="tipo" :value="doc.tipo">
                <button v-if="a[doc.tipo + '_status'] !== 'lancada'" class="link-botao" name="acao" value="lancada">já lancei à mão</button>
                <button v-else class="link-botao" name="acao" value="desfazer" :data-confirmar="`Voltar ${doc.nome} para não lançada?`">desfazer</button>
              </form>
            </div>
          </div>
        </div>
      </div>
      <p v-if="!a.uso_finalizado_em && a.status === 'aberto'" class="pequeno" style="color:#8a5a00;margin:0 0 .4rem">A sala ainda não finalizou o registro de uso.</p>
      <!-- v18.12.2: a lista de materiais fica fechada (a tela é para lançar, não para ler item a item) -->
      <details class="itens-doc">
        <summary><strong>{{ a.itens.length }} material(is)</strong> · {{ totalUnidades(a) }} unidade(s)
          <span class="suave pequeno">— ver os materiais e lotes</span></summary>
      <div class="tabela-rolagem"><table>
        <thead><tr><th>Código AGHU</th><th>Material</th><th class="num">Qtd</th><th>Lote (qtd)</th></tr></thead>
        <tbody>
          <tr v-for="(i, n) in a.itens" :key="n" :class="{ 'sem-cod': !i.codigo_aghu }">
            <td class="mono">{{ i.codigo_aghu || 'sem código' }}</td>
            <td>{{ i.descricao }} <span v-if="i.consignado" class="etiqueta pequeno">consignado</span></td>
            <td class="num"><strong>{{ i.quantidade }}</strong></td>
            <td class="mono pequeno">
              <template v-if="i.lotes_qtd?.length"><span v-for="(l, k) in i.lotes_qtd" :key="k">{{ k ? ' · ' : '' }}{{ l.lote || 'sem lote' }} ({{ l.quantidade }})</span></template>
              <template v-else>{{ i.lotes.join(', ') }}</template></td>
          </tr>
        </tbody>
      </table></div>
      </details>
      <p v-if="a.sem_codigo" class="pequeno" style="color:var(--vermelho, #b3261e);margin:.4rem 0 0">
        {{ a.sem_codigo }} item(ns) sem código AGHU: o robô não lança — inclua à mão no AGHU.</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import EscolhaUnidade from '../../components/opme/EscolhaUnidade.vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const emit = defineEmits(['recarregar']);
const { f, postJson, baixar } = useTela();

// v18.7: o robô roda no computador de quem lança (o mesmo robô instalado da NF).
const chamando = ref('');
const msgRobo = ref('');
const erroRobo = ref(false);
// v18.67: quatro RMs, uma por natureza de material (Camila, 08/12/2026) — o AGHU
// separa a requisição assim, então o TraceOPME lança cada uma na sua vez.
const DOCS = [
  { tipo: 'consumo', nome: 'Nota de consumo' },
  { tipo: 'rm', nome: 'RM de OPME' },
  { tipo: 'caixa', nome: 'RM de material hospitalar' },
  { tipo: 'medicamento', nome: 'RM de medicamento' },
  { tipo: 'consignado', nome: 'RM de consignado' },
];

function totalUnidades(a: any) {
  return (a.itens || []).reduce((s: number, i: any) => s + (Number(i.quantidade) || 0), 0);
}
async function lancar(a: any, tipo: string) {
  if (tipo !== 'todas_rms' && a[tipo + '_status'] === 'em_lancamento'
      && !window.confirm('O robô já foi chamado para este paciente. Abrir de novo?')) return;
  chamando.value = a.id_atendimento + tipo;
  msgRobo.value = '';
  try {
    const r: any = await postJson(`/farmacia/nota-consumo/${a.id_atendimento}/aghu/lancar`, { servidor: window.location.origin, tipo });
    erroRobo.value = !r.ok;
    msgRobo.value = r.mensagem + (r.ok ? ' Se nada abrir em alguns segundos, o robô não está instalado neste computador (baixe o instalador acima).' : '');
    if (r.ok && r.link) window.location.href = r.link;
    setTimeout(() => emit('recarregar'), 1500);
  } catch {
    erroRobo.value = true;
    msgRobo.value = 'Falha de conexão com o TraceOPME. Tente de novo.';
  } finally {
    chamando.value = '';
  }
}

// ---------------------------------------------- v18.64: fila de pacientes
// Camila: "poderia ter uma opção para adicionar todos ou mais de um paciente
// ao mesmo tempo". Marca-se aqui; quem já está lançado naquele documento sai
// da conta sozinho, para o botão dizer quantos de fato vão.
const marcas = ref<Record<string, boolean>>({});
const marcados = computed(() => (props.d.atendimentos || []).filter((a: any) => marcas.value[a.id_atendimento]));

// v18.77: as RMs deste paciente que ainda não foram lançadas, na ordem em que
// o robô vai percorrê-las: OPME → material hospitalar → medicamento → consignado.
const ORDEM_DAS_RMS = ['rm', 'caixa', 'medicamento', 'consignado'];
function rmsPendentes(a: any) {
  return ORDEM_DAS_RMS
    .map((tipo) => DOCS.find((d) => d.tipo === tipo)!)
    // só as que têm material: é o mesmo critério do servidor (iniciar_rms).
    // Sem a contagem, o cartão prometia quatro RMs num paciente que só tem OPME.
    .filter((doc) => a[doc.tipo + '_status'] !== 'lancada' && Number(a[doc.tipo + '_qtd']) > 0);
}
function porLancar(tipo: string) {
  return marcados.value.filter((a: any) => a[tipo + '_status'] !== 'lancada');
}
function marcarTodos(ligar: boolean) {
  const novas: Record<string, boolean> = {};
  if (ligar) for (const a of props.d.atendimentos || []) novas[a.id_atendimento] = true;
  marcas.value = novas;
}
async function lancarFila(tipo: string) {
  const alvos = porLancar(tipo);
  if (!alvos.length) return;
  const doc = DOCS.find((x) => x.tipo === tipo)?.nome || tipo;
  if (!window.confirm(`Lançar ${doc} de ${alvos.length} paciente(s) no AGHU, um atrás do outro?\n\n`
                      + alvos.map((a: any) => `· ${a.prontuario} — ${a.paciente || 'sem nome'}`).join('\n')
                      + '\n\nO robô abre o AGHU uma vez e percorre a fila. Quem grava cada requisição é você.')) return;
  chamando.value = 'fila' + tipo;
  msgRobo.value = '';
  try {
    const r: any = await postJson('/farmacia/nota-consumo/aghu/lancar-lote',
      { servidor: window.location.origin, tipo, atendimentos: alvos.map((a: any) => a.id_atendimento) });
    erroRobo.value = !r.ok;
    msgRobo.value = r.mensagem + (r.ok ? ' Se nada abrir em alguns segundos, o robô não está instalado neste computador (baixe o instalador acima).' : '');
    if (r.ok && r.link) window.location.href = r.link;
    setTimeout(() => emit('recarregar'), 1500);
  } catch {
    erroRobo.value = true;
    msgRobo.value = 'Falha de conexão com o TraceOPME. Tente de novo.';
  } finally {
    chamando.value = '';
  }
}
</script>

<style scoped>
.filtros-nc { display: flex; gap: 1rem; align-items: flex-end; flex-wrap: wrap; }
.filtros-nc .marcar { display: flex; gap: .4rem; align-items: center; margin-bottom: .5rem; }
.pac { border-left: 5px solid #8a94a3; }
.pac.marcado { border-left-color: #1f6fc4; background: #f5f9ff; }

/* v18.64: barra da fila */
.fila { display: flex; gap: 1rem; align-items: center; justify-content: space-between; flex-wrap: wrap; }
.fila.tem { border-left: 5px solid #1f6fc4; }
.fila-esq { display: flex; flex-direction: column; gap: .15rem; flex: 1 1 320px; }
.fila-dir { display: flex; gap: .6rem; align-items: center; flex-wrap: wrap; }
.caixinha { display: flex; align-items: center; padding-top: .2rem; }
.caixinha input { width: 1.15rem; height: 1.15rem; cursor: pointer; }

.pac-topo { display: flex; gap: 1rem; align-items: flex-start; flex-wrap: wrap; margin-bottom: .5rem; }
.pac-id { flex: 1 1 280px; display: flex; flex-direction: column; gap: .1rem; }
.pac-id .nome { font-size: 1.08rem; }
.docs { display: flex; gap: .6rem; flex-wrap: wrap; }
.doc { border: 1px solid #e3e7ed; border-left: 4px solid #1f6fc4; border-radius: 10px; padding: .45rem .7rem; min-width: 250px;
  display: flex; flex-direction: column; gap: .25rem; }
.doc.st-lancada { border-left-color: #1e9e5a; } .doc.st-em_lancamento { border-left-color: #b7791f; }
.doc-cab { display: flex; gap: .5rem; align-items: center; justify-content: space-between; }
.doc-acoes { display: flex; gap: .6rem; align-items: center; }
.link-botao { background: none; border: 0; padding: 0; color: var(--azul, #0c3a67); text-decoration: underline; cursor: pointer; font-size: .85rem; }
.sem-cod td { color: #b3261e; }
.itens-doc > summary { cursor: pointer; padding: .35rem 0; }
.itens-doc[open] > summary { margin-bottom: .4rem; }
</style>
