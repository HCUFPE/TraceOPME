<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Caixa padrão</h1>
        <p>Medicamento e material hospitalar do formulário de dispensação. Lance a
           quantidade <strong>utilizada</strong> em cada item e mande para a requisição de
           material do AGHU — numa requisição só. Aqui não se bipa nem se escolhe lote.</p>
      </div>
      <div class="acoes">
        <a class="botao secundario" href="/farmacia/caixas-padrao">Editar as listas</a>
        <a class="botao secundario" href="/farmacia">Voltar</a>
      </div>
    </div>

    <!-- ------------------------------------------------ escolher o paciente -->
    <form method="get" action="/farmacia/caixa-padrao" class="cartao">
      <div class="filtros">
        <div class="campo">
          <label>Data</label>
          <input type="date" name="data" :defaultValue="d.data">
        </div>
        <div class="campo cresce">
          <label>Paciente do dia</label>
          <select name="id_atendimento">
            <option value="">— escolha o paciente —</option>
            <option v-for="a in d.agenda" :key="a.id_atendimento" :value="a.id_atendimento"
                    :selected="a.id_atendimento === d.id_atendimento">
              {{ a.prontuario }} — {{ a.paciente || 'sem nome' }}<template v-if="a.sala"> · sala {{ a.sala }}</template>
            </option>
          </select>
        </div>
        <button class="botao secundario">Abrir</button>
      </div>
      <p v-if="!d.agenda?.length" class="suave pequeno" style="margin:.6rem 0 0">
        Nenhum procedimento nesta unidade em {{ f.dataBr(d.data) }}.
      </p>
    </form>

    <!-- ------------------------------------------- v18.64: lançar vários de uma vez -->
    <!-- Camila: "poderia ter uma opção para adicionar todos ou mais de um paciente ao
         mesmo tempo". A quantidade é digitada paciente a paciente; o LANÇAMENTO pode
         ir em fila — ela digita a manhã inteira e manda tudo num link só. -->
    <details v-if="d.fila?.length" class="cartao fila-caixa" :open="abrirFila">
      <summary>
        <strong>Lançar vários pacientes de uma vez</strong>
        <span class="pequeno suave"> — {{ d.fila.length }} paciente(s) do dia com quantidade e sem RM no AGHU</span>
      </summary>
      <p class="pequeno suave" style="margin:.5rem 0 .7rem">
        Marque quem já está digitado e mande numa vez: o robô abre o AGHU uma vez e faz um
        paciente atrás do outro. Cada um continua com a <strong>sua</strong> requisição — quem grava é você.
      </p>
      <ul class="lista-fila">
        <li v-for="p in d.fila" :key="p.id_atendimento" :class="{ marcado: marcas[p.id_atendimento] }">
          <label>
            <input type="checkbox" v-model="marcas[p.id_atendimento]">
            <strong class="mono">{{ p.prontuario }}</strong>
            <span>{{ p.paciente || 'sem nome' }}</span>
            <span class="pequeno suave">{{ p.itens }} item(ns) · {{ p.unidades }} unidade(s)<template
              v-if="p.sala"> · sala {{ p.sala }}</template></span>
            <span v-if="p.status === 'em_lancamento'" class="etiqueta amarelo pequeno">robô já chamado</span>
          </label>
        </li>
      </ul>
      <div class="barra-fila">
        <button type="button" class="link-botao" @click="marcarTodos(true)">marcar todos</button>
        <button type="button" class="link-botao" :disabled="!marcados.length" @click="marcarTodos(false)">limpar</button>
        <button type="button" class="botao" :disabled="!marcados.length || chamandoFila" @click="lancarFila">
          {{ chamandoFila ? 'Abrindo…' : `Lançar ${marcados.length || ''} no AGHU em fila` }}</button>
      </div>
      <p v-if="msgFila" :class="['aviso', erroFila ? 'erro' : 'info']" style="margin:.8rem 0 0">{{ msgFila }}</p>
    </details>

    <div v-if="!d.atendimento" class="cartao">
      <p class="vazio">Escolha a data e o paciente para lançar a caixa padrão.</p>
    </div>

    <template v-else>
      <!-- ------------------------------------------- situação da RM no AGHU -->
      <div :class="['cartao', 'faixa-rm', d.status === 'lancada' ? 'ok' : d.status === 'em_lancamento' ? 'meio' : '']">
        <div>
          <strong>{{ d.atendimento.prontuario }}</strong> — {{ d.atendimento.paciente || 'sem nome' }}
          <span class="pequeno suave"><template v-if="d.atendimento.sala"> · sala {{ d.atendimento.sala }}</template>
            · {{ f.dataBr(d.data) }}</span>
          <div class="pequeno suave" v-if="d.status === 'lancada'">
            RM lançada no AGHU em {{ f.dataHoraBr(d.lancado_em) }}<template v-if="d.lancado_por"> por {{ d.lancado_por }}</template>.
          </div>
          <div class="pequeno suave" v-else-if="d.resumo">
            {{ d.resumo.itens }} item(ns) com quantidade · {{ d.resumo.unidades }} unidade(s) ·
            {{ d.resumo.para_rm.length }} linha(s) na RM.
          </div>
        </div>
        <div class="acoes-rm">
          <button v-if="d.status !== 'lancada'" type="button" class="botao" :disabled="chamando || !podeLancar"
                  @click="lancar">
            {{ chamando ? 'Abrindo…' : d.status === 'em_lancamento' ? 'Abrir o robô de novo' : 'Lançar no AGHU' }}</button>
          <form method="post" :action="`/farmacia/caixa-padrao/${d.id_atendimento}/marcar`" style="display:inline">
            <input type="hidden" name="data" :value="d.data">
            <button v-if="d.status !== 'lancada'" class="link-botao" name="acao" value="lancada">já lancei à mão</button>
            <button v-else class="link-botao" name="acao" value="desfazer"
                    data-confirmar="Desfazer o lançamento desta RM no TraceOPME? (não mexe no AGHU)">desfazer</button>
          </form>
        </div>
      </div>
      <p v-if="erro" class="aviso erro">{{ erro }}</p>

      <!-- ------------------------------------------------ as listas e as quantidades -->
      <div class="cartao abas-caixa">
        <a v-for="c in d.caixas" :key="c.id_caixa"
           :class="['botao', 'pequeno', c.id_caixa === d.id_caixa ? '' : 'secundario']"
           :href="`/farmacia/caixa-padrao?data=${d.data}&id_atendimento=${d.id_atendimento}&id_caixa=${c.id_caixa}`">
          {{ c.nome }} ({{ c.total_itens }})</a>
      </div>

      <form method="post" action="/farmacia/caixa-padrao/salvar">
        <input type="hidden" name="data" :value="d.data">
        <input type="hidden" name="id_atendimento" :value="d.id_atendimento">
        <input type="hidden" name="id_caixa" :value="d.id_caixa">

        <div v-for="b in d.blocos" :key="b.caixa.id_caixa" class="cartao">
          <h2 style="margin-top:0">{{ b.caixa.nome }}</h2>
          <!-- v18.59: são 58 itens nesta lista e 47 na outra. Procurar a gaze a
               olho é trabalho demais; o filtro só ESCONDE a linha (v-show), então
               a quantidade digitada continua indo no formulário. -->
          <div class="filtro-itens">
            <input type="text" v-model="procura" placeholder="Filtrar por material ou código do AGHU">
            <label class="marcar"><input type="checkbox" v-model="soLancados"> só os que têm quantidade</label>
            <span class="pequeno suave">{{ visiveis(b.itens).length }} de {{ b.itens.length }}</span>
          </div>
          <table class="tabela lista-caixa">
            <thead>
              <tr><th>AGHU</th><th>Material</th><th class="num">Cota</th><th class="num">Qtd. utilizada</th></tr>
            </thead>
            <tbody>
              <template v-for="(i, n) in b.itens" :key="i.id_item">
                <!-- v18.68: dentro da caixa de medicamentos a divisão é por seção
                     ("Geral" e "Anestesia"); nas de material segue sendo o grupo. -->
                <tr v-if="(n === 0 || faixa(b.itens[n - 1]) !== faixa(i)) && temFaixa(b.itens, i)"
                    class="linha-grupo">
                  <td colspan="4">{{ rotuloFaixa(i) }}</td>
                </tr>
                <tr v-show="combina(i)" :class="{ usado: Number(i.quantidade) > 0 }">
                  <td class="mono">{{ i.codigo_aghu }}</td>
                  <td>{{ i.descricao }}
                    <span v-if="i.controlado" class="etiqueta amarelo pequeno" title="Requisição de entorpecentes">controlado</span>
                  </td>
                  <td class="num suave">{{ i.cota }}</td>
                  <td class="num">
                    <input type="number" min="0" step="1" inputmode="numeric"
                           :name="`q_${i.id_item}`" :defaultValue="i.quantidade || ''"
                           :disabled="d.status === 'lancada'" placeholder="—">
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>

        <div class="cartao barra-salvar">
          <button class="botao" :disabled="d.status === 'lancada'">Salvar quantidades</button>
          <span v-if="d.status === 'lancada'" class="pequeno suave">
            A RM já foi lançada. Desfaça o lançamento para mudar as quantidades.</span>
          <span v-else class="pequeno suave">Item sem quantidade não entra na RM.</span>
        </div>
      </form>

      <!-- ------------------------------------------------ o que vai para a RM -->
      <details v-if="d.resumo?.linhas?.length" class="cartao">
        <summary><strong>O que vai para a RM</strong> — {{ d.resumo.para_rm.length }} linha(s)</summary>
        <p class="pequeno suave" style="margin:.5rem 0">
          O mesmo código nas duas listas vira uma linha só, com a soma. O robô marca
          qualquer lote com saldo no AGHU, o que vence primeiro.
        </p>
        <table class="tabela">
          <thead><tr><th>AGHU</th><th>Material</th><th class="num">Qtd.</th></tr></thead>
          <tbody>
            <tr v-for="i in d.resumo.para_rm" :key="i.codigo">
              <td class="mono">{{ i.codigo }}</td><td>{{ i.descricao }}</td>
              <td class="num"><strong>{{ i.quantidade }}</strong></td>
            </tr>
          </tbody>
        </table>
        <p v-if="d.resumo.controlados?.length" class="aviso" style="margin-top:1rem">
          <strong>{{ d.resumo.controlados.length }} item(ns) controlado(s)</strong> nesta lista
          ({{ d.resumo.controlados.map((c: any) => c.descricao).join(', ') }}).
          Eles entram na mesma RM; a requisição de entorpecentes em papel, com assinatura do
          médico, continua por fora do sistema.
        </p>
      </details>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f, postJson } = useTela();
const chamando = ref(false);
const erro = ref('');
const procura = ref('');
const soLancados = ref(false);

function combina(i: any): boolean {
  if (soLancados.value && !(Number(i.quantidade) > 0)) return false;
  const t = procura.value.trim().toLowerCase();
  if (!t) return true;
  return `${i.descricao} ${i.codigo_aghu}`.toLowerCase().includes(t);
}
const visiveis = (itens: any[]) => (itens || []).filter(combina);
// v18.68: a caixa de medicamentos ficou dividida em duas seções — "Geral" (o que
// vinha dos formulários de vascular e cardiologia) e "Anestesia". Onde não há
// seção, a divisão continua sendo material × medicamento, como antes.
const faixa = (i: any) => String(i?.secao || '') || String(i?.grupo || '');
const rotuloFaixa = (i: any) => {
  if (i?.secao === 'Geral') return 'Medicamentos — geral';
  if (i?.secao === 'Anestesia') return 'Medicamentos — anestesia';
  return i?.grupo === 'Medicamento' ? 'Medicamentos' : 'Material';
};
const temFaixa = (itens: any[], ref: any) =>
  (itens || []).some((i: any) => faixa(i) === faixa(ref) && combina(i));
const podeLancar = computed(() => Number(props.d.resumo?.itens || 0) > 0);

// v18.59: mesmo caminho do robô da RM de OPME — só muda o tipo do documento.
async function lancar() {
  if (props.d.status === 'em_lancamento'
      && !window.confirm('O robô já foi chamado para este paciente. Abrir de novo?')) return;
  chamando.value = true;
  erro.value = '';
  try {
    const r: any = await postJson(
      `/farmacia/nota-consumo/${props.d.id_atendimento}/aghu/lancar`,
      { servidor: window.location.origin, tipo: 'caixa' });
    if (r?.ok && r?.link) window.location.href = r.link;
    else erro.value = r?.mensagem || 'Não consegui chamar o robô.';
  } catch (e: any) {
    erro.value = e?.message || 'Não consegui chamar o robô.';
  } finally {
    chamando.value = false;
  }
}

// ------------------------------------------------- v18.64: fila de pacientes
const marcas = ref<Record<string, boolean>>({});
const chamandoFila = ref(false);
const msgFila = ref('');
const erroFila = ref(false);
const marcados = computed(() => (props.d.fila || []).filter((p: any) => marcas.value[p.id_atendimento]));
// sem paciente aberto, a fila é o que ela veio fazer: já vem aberta.
const abrirFila = computed(() => !props.d.atendimento);

function marcarTodos(ligar: boolean) {
  const novas: Record<string, boolean> = {};
  if (ligar) for (const p of props.d.fila || []) novas[p.id_atendimento] = true;
  marcas.value = novas;
}
async function lancarFila() {
  const alvos = marcados.value;
  if (!alvos.length) return;
  if (!window.confirm(`Lançar a RM da caixa padrão de ${alvos.length} paciente(s) no AGHU, um atrás do outro?\n\n`
                      + alvos.map((p: any) => `· ${p.prontuario} — ${p.paciente || 'sem nome'} (${p.unidades} un.)`).join('\n')
                      + '\n\nO robô abre o AGHU uma vez e percorre a fila. Quem grava cada RM é você.')) return;
  chamandoFila.value = true;
  msgFila.value = '';
  try {
    const r: any = await postJson('/farmacia/nota-consumo/aghu/lancar-lote',
      { servidor: window.location.origin, tipo: 'caixa', atendimentos: alvos.map((p: any) => p.id_atendimento) });
    erroFila.value = !r?.ok;
    msgFila.value = r?.mensagem || 'Não consegui chamar o robô.';
    if (r?.ok && r?.link) window.location.href = r.link;
  } catch (e: any) {
    erroFila.value = true;
    msgFila.value = e?.message || 'Não consegui chamar o robô.';
  } finally {
    chamandoFila.value = false;
  }
}
</script>

<style scoped>
.faixa-rm { display: flex; justify-content: space-between; align-items: center; gap: 1rem; flex-wrap: wrap; }
.faixa-rm.ok { border-left: 4px solid var(--verde, #0a7); }
.faixa-rm.meio { border-left: 4px solid #d9a400; }
.acoes-rm { display: flex; align-items: center; gap: .6rem; flex-wrap: wrap; }
.abas-caixa { display: flex; gap: .4rem; flex-wrap: wrap; }
.lista-caixa td.num, .lista-caixa th.num { text-align: right; }
.lista-caixa input[type=number] { width: 6rem; text-align: right; }
.lista-caixa tr.usado { background: rgba(0, 128, 96, .06); }
.linha-grupo td { font-weight: 700; font-size: .82rem; letter-spacing: .04em;
                  text-transform: uppercase; padding-top: .9rem; }
.filtro-itens { display: flex; gap: .6rem; align-items: center; flex-wrap: wrap; margin: .2rem 0 .8rem; }
.filtro-itens input[type=text] { flex: 1 1 18rem; min-width: 0; }
.marcar { display: inline-flex; align-items: center; gap: .3rem; font-size: .85rem; white-space: nowrap; }
.barra-salvar { display: flex; align-items: center; gap: 1rem; flex-wrap: wrap;
                position: sticky; bottom: 0; z-index: 2; }

/* v18.64: fila de pacientes */
.fila-caixa > summary { cursor: pointer; padding: .2rem 0; }
.lista-fila { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: .2rem; }
.lista-fila li { border: 1px solid #e3e7ed; border-radius: 8px; }
.lista-fila li.marcado { border-color: #1f6fc4; background: #f5f9ff; }
.lista-fila label { display: flex; gap: .6rem; align-items: center; flex-wrap: wrap;
                    padding: .4rem .6rem; cursor: pointer; }
.lista-fila input[type=checkbox] { width: 1.15rem; height: 1.15rem; cursor: pointer; }
.barra-fila { display: flex; gap: .8rem; align-items: center; flex-wrap: wrap; margin-top: .8rem; }
.link-botao { background: none; border: 0; padding: 0; color: var(--azul, #0c3a67);
              text-decoration: underline; cursor: pointer; font-size: .85rem; }
.link-botao:disabled { color: #8a94a3; text-decoration: none; cursor: default; }
</style>
