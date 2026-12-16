<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Comunicar ao fornecedor</h1>
        <p>Materiais consignados usados no paciente que ainda precisam ser comunicados
           para o fornecedor emitir a nota fiscal de compra.</p>
      </div>
      <div class="acoes">
        <a class="botao secundario" href="/consignados"> Voltar</a>
      </div>
    </div>

    <form method="get" action="/consignados/comunicar" class="cartao">
      <div class="filtros">
        <div class="campo">
          <label>Situação</label>
          <select name="situacao">
            <option value="a_comunicar" :selected="d.situacao === 'a_comunicar'">falta comunicar</option>
            <option value="comunicado" :selected="d.situacao === 'comunicado'">comunicados, aguardando a NF</option>
            <option value="" :selected="!d.situacao">os dois</option>
          </select>
        </div>
        <button class="botao">Filtrar</button>
      </div>
    </form>

    <div v-if="!d.grupos?.length" class="cartao">
      <p class="vazio">
        {{ d.situacao === 'comunicado'
           ? 'Nenhum material aguardando nota fiscal.'
           : 'Nada a comunicar — todos os usos vinculados já foram comunicados ao fornecedor.' }}
      </p>
    </div>

    <div v-for="g in d.grupos" :key="g.fornecedor" class="cartao">
      <div class="entre" style="flex-wrap:wrap;gap:.6rem;align-items:center">
        <h2 style="margin:0">{{ g.fornecedor }}</h2>
        <div style="display:flex;gap:.5rem;align-items:center;flex-wrap:wrap">
          <span :class="['etiqueta', g.dias_parado >= 30 ? 'vermelho' : (g.dias_parado >= 7 ? 'amarelo' : 'cinza')]">
            {{ g.quantidade }} item(ns) · o mais antigo há {{ g.dias_parado }} dia(s)
          </span>
          <a v-if="podeMarcar" class="botao pequeno secundario"
             :href="`/consignados/comunicar?situacao=${d.situacao || ''}&fornecedor=${encodeURIComponent(g.fornecedor)}`"
             title="Monta a lista destes materiais pronta para colar no e-mail do fornecedor">
            Montar o e-mail deste fornecedor
          </a>
        </div>
      </div>

      <form method="post" action="/consignados/comunicar/marcar">
        <input type="hidden" name="voltar" :value="urlAtual">
        <div class="tabela-rolagem" style="margin-top:.6rem">
          <table>
            <thead><tr>
              <th><input type="checkbox" @change="marcarTodos($event)"
                         title="marcar todos deste fornecedor"></th>
              <th>Produto (descrição AGHU)</th><th>Lote</th><th>Validade</th><th>Nº série</th>
              <th>Prontuário</th><th>Paciente</th><th>Procedimento</th><th>Médico</th>
              <th>Unidade</th><th>Usado em</th>
              <th>Empenho</th><th>Situação</th>
            </tr></thead>
            <tbody>
              <tr v-for="i in g.itens" :key="i.id_vinculo">
                <td><input type="checkbox" name="id_vinculo" :value="i.id_vinculo"></td>
                <td>{{ i.descricao_hc }}<br>
                  <span class="suave pequeno mono">AGHU {{ i.codigo_aghu || '—' }}<template
                    v-if="i.codigo_consignado"> · consignado {{ i.codigo_consignado }}</template></span></td>
                <td class="mono">{{ i.nLote || '—' }}</td>
                <td>{{ f.dataBr(i.dVal) || '—' }}</td>
                <td class="mono">{{ i.numero_serie || '—' }}</td>
                <td>{{ i.prontuario || '—' }}</td>
                <td>{{ i.paciente || '—' }}<template v-if="i.sala"><br><span class="suave pequeno">sala {{ i.sala }}</span></template></td>
                <td class="pequeno" style="max-width:16rem">{{ i.procedimento || '—' }}</td>
                <td class="pequeno">{{ i.medico || '—' }}</td>
                <td class="pequeno">{{ i.unidade_rotulo }}</td>
                <td class="pequeno">{{ f.dataBr(String(i.data_vinculo).slice(0, 10)) }}</td>
                <td class="pequeno mono">{{ i.numero_empenho || '—' }}</td>
                <td class="pequeno">
                  <span :class="['etiqueta', i.situacao_comunicacao === 'comunicado' ? 'azul' : 'amarelo']"
                  >{{ i.rotulo_comunicacao }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="entre" style="flex-wrap:wrap;gap:.6rem;align-items:flex-end;margin-top:.8rem">
          <div v-if="podeMarcar" class="campo" style="margin:0;flex:1;min-width:220px">
            <label class="pequeno">Observação <span class="opcional">(opcional)</span></label>
            <input type="text" name="observacao" placeholder="Ex.: e-mail enviado para o representante">
          </div>
          <p v-else class="pequeno suave" style="margin:0;flex:1;min-width:220px">
            Estes já foram comunicados. O que falta é a nota fiscal chegar — registre o
            número abaixo. O histórico completo fica em
            <a href="/consignados/vinculados?aba=todos">Todos os vinculados</a>.
          </p>
          <button v-if="podeMarcar" class="botao">Marcar os selecionados como comunicados</button>
          <button v-else class="botao secundario" name="desmarcar" value="1"
            >Desmarcar a comunicação dos selecionados</button>
        </div>
      </form>

      <!-- v18.76 — Camila (13/12/2026): "esses itens faltam comunicar ao
           fornecedor e está disponível para registrar a NF. Isso é um erro.
           quando tem o filtro de aguardando NF aí sim era para aparecer a opção
           com mais evidência de colocar a NF."

           A regra do processo é uma só: a nota vem DEPOIS da comunicação. O
           backend já barra desde a v18.75; o que faltava era a tela não
           oferecer. Na fila do "falta comunicar" o bloco some; na dos que
           aguardam a nota ele deixa de ser um "details" escondido e vira o
           trabalho principal da tela. -->
      <div v-if="prontosParaNf(g).length" class="cartao destaque" style="margin-top:.8rem">
        <h3 style="margin-top:0">A nota fiscal chegou?</h3>
        <p class="pequeno suave" style="margin:.2rem 0 .8rem">
          Marque os itens que vieram nesta nota e informe o número. Registrar a NF fecha o
          ciclo: o material sai da fila de pendências.
        </p>
        <form method="post" action="/consignados/comunicar/nf">
          <input type="hidden" name="voltar" :value="urlAtual">
          <div class="tabela-rolagem" style="max-height:220px">
            <table>
              <thead><tr>
                <th><input type="checkbox" @change="marcarTodos($event)" title="marcar todos"></th>
                <th>Material</th><th>Lote</th><th>Paciente</th><th>Comunicado em</th>
              </tr></thead>
              <tbody>
                <tr v-for="i in prontosParaNf(g)" :key="`nf-${i.id_vinculo}`">
                  <td style="width:1%"><input type="checkbox" name="id_vinculo" :value="i.id_vinculo"></td>
                  <td class="pequeno">{{ i.descricao_hc }}</td>
                  <td class="mono pequeno">{{ i.nLote || '—' }}</td>
                  <td class="pequeno">{{ i.paciente || '—' }}</td>
                  <td class="pequeno">{{ f.dataBr(String(i.comunicado_em).slice(0, 10)) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="entre" style="gap:.6rem;align-items:flex-end;flex-wrap:wrap;margin-top:.8rem">
            <div class="campo" style="margin:0">
              <label class="pequeno">Número da NF</label>
              <input type="text" name="nf_numero" placeholder="Ex.: 70779" required>
            </div>
            <button class="botao">Registrar NF</button>
          </div>
        </form>
      </div>
    </div>

    <div v-if="d.texto_email" class="cartao">
      <div class="entre" style="align-items:center;flex-wrap:wrap;gap:.6rem">
        <h2 style="margin:0">Texto para o e-mail — {{ d.fornecedor }}</h2>
        <button class="botao pequeno secundario" type="button" @click="copiar">
          {{ copiado ? 'Copiado' : 'Copiar' }}
        </button>
      </div>
      <p class="pequeno suave" style="margin:.4rem 0 .6rem">
        Leva o que o fornecedor precisa para emitir a nota. Confira antes de enviar —
        o sistema não manda e-mail nenhum.
      </p>
      <textarea ref="caixa" rows="16" readonly
                style="width:100%;font-family:var(--fonte-mono, monospace);font-size:.85rem"
                >{{ d.texto_email }}</textarea>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();

// v18.73 — Camila (11/12/2026): "Depois de comunicado não faz sentido ter o
// botão de 'marcar como comunicado'." Na aba dos que aguardam a NF o trabalho
// é outro: registrar a nota, ou desmarcar o que foi marcado por engano.
const podeMarcar = computed(() => props.d.situacao !== 'comunicado');

// A nota só pode ser registrada em quem já foi comunicado. Na aba "falta
// comunicar" nenhum item serve, e oferecer o formulário ali convida ao erro
// que o backend recusa. Por grupo, e não pelo filtro da tela, porque em "os
// dois" o mesmo fornecedor pode ter itens nas duas situações.
function prontosParaNf(g: any) {
  return (g.itens || []).filter((i: any) => i.comunicado && !i.tem_nf);
}
const caixa = ref<HTMLTextAreaElement | null>(null);
const copiado = ref(false);

const urlAtual = computed(() => {
  const p = new URLSearchParams();
  if (props.d.situacao) p.set('situacao', props.d.situacao);
  const q = p.toString();
  return `/consignados/comunicar${q ? `?${q}` : ''}`;
});

function marcarTodos(evento: Event) {
  const marcar = (evento.target as HTMLInputElement).checked;
  const formulario = (evento.target as HTMLElement).closest('form');
  if (!formulario) return;
  formulario.querySelectorAll<HTMLInputElement>('input[name="id_vinculo"]')
    .forEach((c) => { c.checked = marcar; });
}

async function copiar() {
  const texto = props.d.texto_email || '';
  try {
    await navigator.clipboard.writeText(texto);
  } catch {
    caixa.value?.select();
    document.execCommand('copy');
  }
  copiado.value = true;
  window.setTimeout(() => { copiado.value = false; }, 2000);
}
</script>
