<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>{{ titulo }}</h1>
        <p><strong>{{ d.descricao }}</strong><template v-if="disp.paciente"> · {{ disp.paciente }}</template></p>
        <p class="pequeno">Dispensado pela farmácia ({{ disp.criado_por }}) em {{ f.dataHoraBr(disp.criado_em) }}
          <template v-if="disp.status === 'confirmada'"> · recebido na sala por <span class="etiqueta verde">{{ disp.recebido_por }}</span>
            em {{ f.dataHoraBr(disp.confirmada_em) }}</template></p>
      </div>
      <div class="acoes">
        <a class="botao" data-baixar :href="`/dispensacoes/${disp.id_dispensacao}/pdf`">Baixar PDF para a sala</a>
        <a v-if="d.finalizada" class="botao secundario" href="/farmacia/atendimentos"> Dispensar outro paciente</a>
        <a class="botao secundario" :href="d.voltar"> {{ d.finalizada ? 'Voltar à dispensação' : 'Voltar' }}</a>
      </div>
    </div>

    <template v-if="conferirSala">
      <!-- v18.3: primeiro abre a sala, depois dá ciência do material. -->
      <form v-if="d.pode_dar_ciencia && !d.sala_aberta" method="post" class="cartao abrir-primeiro"
            :action="`/sala-procedimento/atendimento/${disp.id_atendimento}/abrir-sala`">
        <input type="hidden" name="voltar" :value="`/sala-procedimento/atendimento/${disp.id_atendimento}`">
        <div>
          <h2 style="margin:0">1º passo: abrir a sala</h2>
          <p style="margin:.3rem 0 0">A sala ainda não foi aberta para este paciente. Abra a sala e, em seguida, dê ciência do material.</p>
        </div>
        <button class="botao" style="font-size:1.1rem;padding:.8rem 1.5rem">▶ Abrir sala</button>
      </form>
      <form method="post" :action="`/dispensacoes/${disp.id_dispensacao}/confirmar`" :class="['cartao', { bloqueado: d.pode_dar_ciencia && !d.sala_aberta }]" id="form-receb" @submit="aoEnviar">
        <input v-for="item in disp.pendentes" :key="item.id_item" type="hidden" name="item_conferido" :value="item.id_item">
        <h2>1. Confira o material ({{ disp.pendentes.length }} un.)</h2>
        <div style="display:flex;gap:1.2rem;flex-wrap:wrap;margin:.3rem 0 .6rem">
          <label style="display:flex;gap:.4rem;align-items:center;font-weight:600">
            <input type="radio" name="modo" value="lista" v-model="modo" style="width:auto"> Conferir pela lista</label>
          <label style="display:flex;gap:.4rem;align-items:center;font-weight:600">
            <input type="radio" name="modo" value="bipando" v-model="modo" style="width:auto"> Conferir bipando o material</label>
        </div>
        <p v-if="modo === 'lista'" class="pequeno suave" id="ajuda-lista">Tudo vem marcado. Itens do mesmo material, lote e validade aparecem juntos com a quantidade total.
          <strong>Desmarque (ou ajuste a quantidade) do que não chegou</strong> — fica como “não recebido” até a farmácia conferir onde está.</p>
        <div v-else id="bloco-bip">
          <p class="pequeno suave">Bipe cada material que chegou. Caixa de consignado: bipe o código da <strong>caixa</strong> — marca a caixa inteira.
            O que <strong>não</strong> for bipado fica como “não recebido” até a farmácia conferir onde está.</p>
          <label for="bip-receb">Bipe o código de barras</label>
          <input type="text" id="bip-receb" ref="campoBip" v-model="codigo" autocomplete="off" placeholder="aguardando leitura…"
                 style="font-size:1.4rem;padding:.7rem;text-align:center" @keydown.enter.prevent="bipar">
          <div style="display:flex;gap:1rem;align-items:center;margin:.5rem 0 .8rem;flex-wrap:wrap">
            <span class="etiqueta azul" style="font-size:1rem"><span id="bip-contagem">{{ Object.keys(bipados).length }}</span> de {{ disp.pendentes.length }} item(ns) bipado(s)</span>
            <span class="pequeno" id="bip-resultado" :style="{ color: resultado.ok ? 'var(--verde)' : 'var(--vermelho)' }">{{ resultado.texto }}</span>
          </div>
        </div>
        <div class="tabela-rolagem"><table>
          <thead><tr><th>Recebido?</th><th>Material</th><th>AGHU</th><th>Lote</th><th>Validade</th><th>Qtd.</th><th>Caixa</th></tr></thead>
          <tbody>
            <!-- Caixa de consignado: uma linha só — a sala confere a CAIXA, não cada item. -->
            <tr v-for="g in grupos" :key="'cx' + g.caixa" data-item="caixa" :style="linhaOk(g.valor) ? 'background:var(--verde-claro)' : ''">
              <td><input v-show="modo === 'lista'" type="checkbox" :checked="!!marcadosCaixa[g.valor]"
                         @change="marcadosCaixa[g.valor] = ($event.target as HTMLInputElement).checked"
                         :disabled="modo !== 'lista'" style="width:1.4rem;height:1.4rem">
                  <template v-if="modo === 'bipando'"><span v-if="completo(g.valor)" class="etiqueta verde marca-bip">✔ bipada</span>
                    <span v-else class="etiqueta cinza marca-falta">não bipada</span></template></td>
              <td colspan="4"><strong>Caixa {{ g.caixa }}</strong> — {{ g.itens.length }} item(ns)
                <details class="pequeno"><summary style="cursor:pointer">ver os itens</summary>
                  <div v-for="i in g.resumo" :key="i.chave"><strong v-if="i.qtd > 1">{{ i.qtd }}× </strong>{{ i.produto }} · AGHU {{ i.codigo_aghu || '—' }} · lote {{ i.nLote || '—' }} · val. {{ f.dataBr(i.dVal) || '—' }}</div>
                </details></td>
              <td class="mono" style="text-align:center"><span v-if="g.itens.length > 1" class="etiqueta azul">{{ g.itens.length }}</span><span v-else>1</span></td>
              <td class="mono pequeno">{{ g.caixa }}</td>
            </tr>
            <!-- Itens avulsos agrupados por material (AGHU) + lote + validade -->
            <tr v-for="g in gruposSoltos" :key="'g-' + g.chave" :data-item="g.ids.join(',')" :style="estiloGrupo(g)">
              <td>
                <div v-if="modo === 'lista'" style="display:flex;align-items:center;gap:.45rem;flex-wrap:nowrap">
                  <input type="checkbox" :checked="(qtdRecebida[g.chave] ?? 0) > 0"
                         @change="alternarGrupo(g, ($event.target as HTMLInputElement).checked)"
                         style="width:1.4rem;height:1.4rem">
                  <select v-if="g.qtd > 1" v-model.number="qtdRecebida[g.chave]"
                          aria-label="Quantidade recebida" title="Quantidade recebida deste lote e validade"
                          style="width:auto;min-width:4.4rem;padding:.2rem .35rem;font-size:.85rem;margin:0">
                    <option v-for="n in opcoesQtd(g.qtd)" :key="n" :value="n">{{ n }} de {{ g.qtd }}</option>
                  </select>
                </div>
                <template v-else>
                  <span v-if="bipadosNoGrupo(g) === g.qtd" class="etiqueta verde marca-bip">✔ bipado<template v-if="g.qtd > 1"> ({{ g.qtd }}/{{ g.qtd }})</template></span>
                  <span v-else-if="bipadosNoGrupo(g) > 0" class="etiqueta amarelo">{{ bipadosNoGrupo(g) }}/{{ g.qtd }} bipado</span>
                  <span v-else class="etiqueta cinza marca-falta">não bipado<template v-if="g.qtd > 1"> (0/{{ g.qtd }})</template></span>
                </template>
              </td>
              <td>{{ g.produto }}</td>
              <td class="mono pequeno">{{ g.codigo_aghu || '—' }}</td>
              <td class="mono">{{ g.nLote || '—' }}</td>
              <td class="pequeno">{{ f.dataBr(g.dVal) || '—' }}</td>
              <td class="mono" style="text-align:center"><span v-if="g.qtd > 1" class="etiqueta azul">{{ g.qtd }}</span><span v-else>1</span></td>
              <td class="mono pequeno">—</td>
            </tr>
          </tbody>
        </table></div>
        <div v-if="modo === 'lista'" id="recebidos-campos">
          <input v-for="id in recebidosLista" :key="id" type="hidden" name="recebido" :value="id">
        </div>
        <div id="bipados-campos">
          <input v-for="id in Object.keys(bipados)" :key="id" type="hidden" name="bipado" :value="id">
        </div>
        <h2 style="margin-top:1.2rem">2. Dar ciência</h2>
        <template v-if="d.pode_dar_ciencia">
          <p class="pequeno">Fica registrado em nome de <strong>{{ d.nome_logado }}</strong> (usuário logado).</p>
          <button class="botao" :disabled="!d.sala_aberta">Dar ciência do recebimento</button>
          <span v-if="!d.sala_aberta" class="pequeno suave"> Abra a sala primeiro.</span>
        </template>
        <p v-else class="aviso alerta" style="margin:0">Quem dá ciência é a sala de procedimento. Entre com o usuário da sala
          para confirmar o recebimento.</p>
      </form>
      <template v-if="d.cancelar_sala">
        <p class="pequeno" style="margin:1rem 0 0"><strong>Ou:</strong> o procedimento não vai acontecer? Em vez de confirmar
          o recebimento, cancele — todo o material volta para a farmácia.</p>
        <CancelarProcedimento :acao="`/sala-procedimento/atendimento/${disp.id_atendimento}/cancelar`"
                              :dispensados="d.cancelar_sala" :motivos="d.motivos_cancelamento" />
      </template>
    </template>
    <template v-else>
      <div class="cartao">
        <h2>Material dispensado ({{ disp.itens.length }} un.)</h2>
        <div class="tabela-rolagem"><table>
          <thead><tr><th>Material</th><th>AGHU</th><th>Lote</th><th>Validade</th><th>Qtd.</th><th>Caixa</th><th>Situação</th></tr></thead>
          <tbody>
            <tr v-for="g in itensAgrupados" :key="g.chave">
              <td>{{ g.produto }}</td>
              <td class="mono pequeno">{{ g.codigo_aghu || '—' }}</td>
              <td class="mono">{{ g.nLote || '—' }}</td>
              <td class="pequeno">{{ f.dataBr(g.dVal) || '—' }}</td>
              <td class="mono" style="text-align:center"><span v-if="g.qtd > 1" class="etiqueta azul">{{ g.qtd }}</span><span v-else>1</span></td>
              <td class="mono pequeno">{{ g.id_caixa || '—' }}</td>
              <td><span v-if="g.situacao === 'pendente'" class="etiqueta amarelo">aguardando a sala</span>
                  <span v-else-if="g.situacao === 'cancelado'" class="etiqueta cinza">voltou à farmácia (cancelado)</span>
                  <span v-else-if="g.situacao === 'nao_recebido'" class="etiqueta vermelho">sala não recebeu — farmácia conferindo</span>
                  <span v-else class="etiqueta verde">recebido</span></td>
            </tr>
          </tbody>
        </table></div>
      </div>
      <div v-if="d.finalizada" :class="['aviso', disp.status === 'confirmada' ? 'sucesso' : 'info']">
        <template v-if="disp.status === 'confirmada'">A sala já confirmou o recebimento.</template>
        <template v-else>O material saiu da farmácia. Agora a sala abre a sala, confere os materiais e confirma o
          recebimento com seu usuário, na tela da Sala de procedimento — sem bipar de novo.</template>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue';
import CancelarProcedimento from '../../components/opme/CancelarProcedimento.vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f, getJson } = useTela();

const disp = computed(() => props.d.disp);
const titulo = computed(() => {
  if (props.d.finalizada) return 'Dispensa finalizada';
  if (disp.value.status === 'confirmada') return 'Recebimento confirmado';
  if (disp.value.status === 'cancelada') return 'Procedimento cancelado — material devolvido à farmácia';
  return 'Confirmar recebimento na sala';
});
const conferirSala = computed(() => !props.d.finalizada && disp.value.status === 'pendente' && disp.value.pendentes?.length);

interface GrupoSolto {
  chave: string;
  produto: string;
  codigo_aghu: string;
  nLote: string;
  dVal: string;
  ids: string[];
  qtd: number;
}

const norm = (v: any) => String(v ?? '').trim().toUpperCase();
function chaveMaterial(i: any): string {
  return [
    norm(i.codigo_aghu),
    String(i.descritivo_hospital || i.xProd || '').trim(),
    norm(i.nLote),
    String(i.dVal || '').trim(),
  ].join('|');
}

function agruparPorMaterial(lista: any[]): GrupoSolto[] {
  const mapa = new Map<string, GrupoSolto>();
  for (const i of lista) {
    const chave = chaveMaterial(i);
    const existente = mapa.get(chave);
    if (existente) {
      existente.ids.push(String(i.id_item));
      existente.qtd += 1;
    } else {
      mapa.set(chave, {
        chave,
        produto: i.descritivo_hospital || i.xProd || '',
        codigo_aghu: i.codigo_aghu || '',
        nLote: i.nLote || '',
        dVal: i.dVal || '',
        ids: [String(i.id_item)],
        qtd: 1,
      });
    }
  }
  return Array.from(mapa.values());
}

const grupos = computed(() => {
  const mapa: Record<string, any[]> = {};
  (disp.value.pendentes || []).filter((i: any) => i.id_caixa).forEach((i: any) => {
    (mapa[i.id_caixa] = mapa[i.id_caixa] || []).push(i);
  });
  return Object.keys(mapa).sort().map((caixa) => ({
    caixa,
    itens: mapa[caixa],
    resumo: agruparPorMaterial(mapa[caixa]),
    valor: mapa[caixa].map((i: any) => i.id_item).join(','),
  }));
});
const soltos = computed(() => (disp.value.pendentes || []).filter((i: any) => !i.id_caixa));
const gruposSoltos = computed(() => agruparPorMaterial(soltos.value));

const itensAgrupados = computed(() => {
  const mapa = new Map<string, any>();
  for (const i of (disp.value.itens || [])) {
    const chave = [chaveMaterial(i), norm(i.id_caixa), String(i.situacao || '')].join('|');
    const existente = mapa.get(chave);
    if (existente) {
      existente.qtd += 1;
    } else {
      mapa.set(chave, {
        chave,
        produto: i.descritivo_hospital || i.xProd || '',
        codigo_aghu: i.codigo_aghu || '',
        nLote: i.nLote || '',
        dVal: i.dVal || '',
        id_caixa: i.id_caixa || '',
        situacao: i.situacao || '',
        qtd: 1,
      });
    }
  }
  return Array.from(mapa.values());
});

const modo = ref<'lista' | 'bipando'>('lista');
const marcadosCaixa = reactive<Record<string, boolean>>({});
const qtdRecebida = reactive<Record<string, number>>({});
watch(grupos, (gs) => gs.forEach((g) => { if (!(g.valor in marcadosCaixa)) marcadosCaixa[g.valor] = true; }), { immediate: true });
watch(gruposSoltos, (gs) => gs.forEach((g) => {
  if (!(g.chave in qtdRecebida)) qtdRecebida[g.chave] = g.qtd;
  else if (qtdRecebida[g.chave] > g.qtd) qtdRecebida[g.chave] = g.qtd;
}), { immediate: true });

const bipados = reactive<Record<string, boolean>>({});
const codigo = ref('');
const resultado = reactive({ ok: true, texto: '' });
const campoBip = ref<HTMLInputElement | null>(null);

function opcoesQtd(max: number): number[] {
  return Array.from({ length: max + 1 }, (_, i) => max - i);
}
function alternarGrupo(g: GrupoSolto, marcado: boolean) {
  qtdRecebida[g.chave] = marcado ? g.qtd : 0;
}
function bipadosNoGrupo(g: GrupoSolto): number {
  return g.ids.filter((id) => !!bipados[id]).length;
}
function estiloGrupo(g: GrupoSolto): string {
  if (modo.value === 'bipando') {
    const n = bipadosNoGrupo(g);
    if (n === g.qtd) return 'background:var(--verde-claro)';
    if (n > 0) return 'background:#fef9e7';
    return '';
  }
  const q = qtdRecebida[g.chave] ?? g.qtd;
  if (q > 0 && q < g.qtd) return 'background:#fef9e7';
  return '';
}

const recebidosLista = computed<string[]>(() => {
  const ids: string[] = [];
  for (const g of grupos.value) {
    if (marcadosCaixa[g.valor]) ids.push(...g.itens.map((i: any) => String(i.id_item)));
  }
  for (const g of gruposSoltos.value) {
    const q = Math.max(0, Math.min(g.qtd, Number(qtdRecebida[g.chave] ?? 0)));
    ids.push(...g.ids.slice(0, q));
  }
  return ids;
});

function completo(valor: string) { return valor.split(',').every((id) => !!bipados[id]); }
function linhaOk(valor: string) { return modo.value === 'bipando' && completo(valor); }

watch(modo, async (m) => { if (m === 'bipando') { await nextTick(); campoBip.value?.focus(); } });

function som(freq: number) {
  try {
    const c = new (window.AudioContext || (window as any).webkitAudioContext)();
    const o = c.createOscillator();
    o.frequency.value = freq; o.connect(c.destination); o.start(); o.stop(c.currentTime + 0.12);
  } catch { /* som é acessório */ }
}

async function bipar() {
  const c = codigo.value.trim();
  codigo.value = '';
  if (!c) return;
  try {
    const r: any = await getJson(`/dispensacoes/${disp.value.id_dispensacao}/identificar`, { codigo: c });
    const ids: string[] = r.ok ? (r.itens || []).map(String) : [];
    const livres = ids.filter((id) => !bipados[id]);
    const novos = r.caixa ? livres : livres.slice(0, 1);
    if (!r.caixa && novos.length && livres.length < ids.length &&
        !window.confirm('Este código já corresponde a um item conferido. Você está recebendo outra peça?')) return;
    if (novos.length) {
      novos.forEach((id) => { bipados[id] = true; });
      resultado.ok = true;
      resultado.texto = `✔ ${c} — recebido${novos.length > 1 ? ` (${novos.length} itens da caixa).` : '.'}`;
      som(880);
    } else {
      resultado.ok = false;
      resultado.texto = r.ok ? `✖ ${c} — já bipado.` : `✖ ${r.mensagem}`;
      som(200);
    }
  } catch {
    resultado.ok = false;
    resultado.texto = 'Falha de conexão — bipe de novo.';
  } finally {
    campoBip.value?.focus();
  }
}

function aoEnviar(e: Event) {
  const b = modo.value === 'bipando';
  const pend = disp.value.pendentes || [];
  const recebidos = b
    ? pend.filter((i: any) => !!bipados[String(i.id_item)]).length
    : recebidosLista.value.length;
  const faltam = pend.length - recebidos;
  if (recebidos === 0) {
    e.preventDefault();
    window.alert(`Nenhum item ${b ? 'bipado' : 'marcado'}. Marque o que chegou.`);
    return;
  }
  if (faltam > 0 && !window.confirm(`${faltam} item(ns) ${b ? 'não foram bipados' : 'foram desmarcados'}`
      + ' e voltarão ao estoque da farmácia como NÃO recebidos pela sala. Confirmar assim mesmo?')) e.preventDefault();
}
</script>

<style scoped>
.abrir-primeiro { display: flex; justify-content: space-between; align-items: center; gap: 1rem; flex-wrap: wrap; border-left: 6px solid #1f6fc4; background: #f3f7fc; }
.bloqueado { opacity: .55; }
</style>
