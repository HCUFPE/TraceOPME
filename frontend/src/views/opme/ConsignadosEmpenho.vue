<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Empenho {{ e.identificacao }}</h1>
        <p>{{ e.fornecedor }} · {{ e.material }} · <CodigosEmpenho :e="e" /></p>
      </div>
      <div class="acoes"><a class="botao secundario" href="/consignados/empenhos">Voltar</a></div>
    </div>

    <div v-if="e.no_limite" class="aviso erro" style="margin-bottom:1rem">
      <strong>{{ e.saldo === 0 ? 'Empenho SEM SALDO.' : 'Limite de segurança atingido.' }}</strong>
      Restam {{ e.saldo }} de {{ e.quantidade_total }} unidade(s) (limite: {{ e.limite }}).
      Providencie novo empenho{{ e.saldo === 0 ? '' : ' antes que o saldo acabe' }}.
    </div>

    <div class="grade grade-4" style="margin-bottom:1.5rem">
      <div class="cartao"><div class="numero">{{ e.quantidade_total }}</div><div class="rotulo">unidades no empenho</div></div>
      <div class="cartao"><div class="numero">{{ e.utilizados }}</div><div class="rotulo">vinculadas / utilizadas</div></div>
      <div class="cartao"><div class="numero">{{ e.saldo }}</div><div class="rotulo">saldo disponível</div></div>
      <div class="cartao"><div class="numero">{{ f.moeda(e.valor_saldo) }}</div><div class="rotulo">valor do saldo</div></div>
    </div>

    <div class="cartao">
      <h2>Dados do empenho</h2>
      <div class="grade grade-2">
        <p><strong>Número do empenho:</strong> {{ e.numero || '—' }}</p>
        <p><strong>Data:</strong> {{ f.dataBr(e.data_empenho) || '—' }}</p>
        <p><strong>Vigência:</strong> {{ f.dataBr(e.vigencia_inicio) || '—' }} a {{ f.dataBr(e.vigencia_fim) || '—' }}
          <span v-if="e.vigencia === 'vencida'" class="etiqueta vermelho">vencida — não recebe débito</span>
          <span v-else-if="e.vigencia === 'futura'" class="etiqueta cinza">ainda não vigente</span></p>
        <p><strong>Nº do processo:</strong> {{ e.numero_processo || '—' }}</p>
        <p><strong>Nº do pregão:</strong> {{ e.numero_pregao || '—' }}</p>
        <p><strong>Nº do registro de licitação:</strong> {{ e.numero_registro || '—' }}</p>
        <p><strong>Quantidade licitada:</strong> {{ e.quantidade_total }} unidade(s)</p>
        <p><strong>Valor unitário:</strong> {{ f.moeda(e.valor_unitario) }}</p>
        <p><strong>Valor total:</strong> {{ f.moeda(e.valor_total) }}</p>
        <p><strong>Limite de segurança:</strong> {{ e.limite }} unidade(s)</p>
        <p><strong>Débito automático:</strong>
          <template v-if="e.pares?.length">cada uso de unidade com o código consignado
            {{ e.codigos_consignado.join(', ') }}</template>
          <template v-else>cada uso de AGHU {{ aghu || '—' }}</template></p>
        <div v-if="e.pares?.length" style="grid-column:1 / -1">
          <strong>Códigos cobertos:</strong>
          <table style="margin-top:.3rem;max-width:36rem"><thead><tr><th>Código consignado</th><th>Código AGHU</th></tr></thead>
            <tbody><tr v-for="p in e.pares" :key="p.consignado"><td class="mono">{{ p.consignado }}</td><td class="mono">{{ p.aghu || '—' }}</td></tr></tbody></table>
        </div>
        <p><strong>Situação:</strong>
          <span :class="['etiqueta', e.status === 'ativo' ? 'verde' : 'cinza']">{{ titulo(e.status) }}</span>
        </p>
      </div>
      <p v-if="e.observacao" class="suave pequeno">{{ e.observacao }}</p>

      <!-- v18.68: corrigir e excluir (Camila, 09/12/2026). Excluir só vale para
           empenho que nunca foi usado; com consumo, o caminho é Encerrar, que
           fecha sem apagar o histórico. -->
      <div class="linha-botoes" style="gap:.5rem;flex-wrap:wrap;margin:.6rem 0">
        <a class="botao secundario pequeno" :href="`/consignados/empenhos/${e.id_empenho}/editar`">Editar dados</a>
        <form v-if="!e.utilizados" method="post" :action="`/consignados/empenhos/${e.id_empenho}/excluir`"
              style="margin:0" data-confirmar="Excluir este empenho? Não dá para desfazer.">
          <input type="hidden" name="motivo" value="excluído na tela do empenho">
          <button class="botao perigo pequeno">Excluir empenho</button>
        </form>
        <span v-else class="pequeno suave">
          {{ e.utilizados }} unidade(s) já debitada(s) — não dá para excluir, só encerrar.
        </span>
      </div>

      <form v-if="e.status === 'ativo'" method="post" :action="`/consignados/empenhos/${e.id_empenho}/encerrar`"
            data-confirmar="Encerrar este empenho? Ele deixa de aparecer como opção para novos vínculos.">
        <div class="campo" style="max-width:420px">
          <label>Motivo do encerramento <span class="opcional">(opcional)</span></label>
          <input type="text" name="motivo" placeholder="Ex.: empenho vencido, saldo zerado e não renovado">
        </div>
        <button class="botao secundario pequeno">Encerrar empenho</button>
      </form>

      <form v-else-if="e.status === 'encerrado'" method="post" :action="`/consignados/empenhos/${e.id_empenho}/reabrir`"
            data-confirmar="Cancelar o encerramento deste empenho? Ele voltará a ficar ativo para novos vínculos.">
        <div class="campo" style="max-width:420px">
          <label>Motivo do cancelamento do encerramento <span class="opcional">(opcional)</span></label>
          <input type="text" name="motivo" placeholder="Ex.: encerrado por engano">
        </div>
        <button class="botao pequeno">Cancelar o encerramento</button>
      </form>
    </div>

    <div class="cartao">
      <div class="entre" style="flex-wrap:wrap;gap:.8rem;align-items:flex-end">
        <h2 style="margin:0">Materiais vinculados</h2>
        <form method="get" :action="`/consignados/empenhos/${e.id_empenho}`"
              style="display:flex;gap:.5rem;align-items:flex-end;flex-wrap:wrap">
          <div class="campo" style="margin:0"><label class="pequeno">De</label>
            <input type="date" name="inicio" :defaultValue="d.inicio"></div>
          <div class="campo" style="margin:0"><label class="pequeno">Até</label>
            <input type="date" name="fim" :defaultValue="d.fim"></div>
          <div class="campo" style="margin:0"><label class="pequeno">Fornecedor</label>
            <select name="comunicacao">
              <option value="" :selected="!d.comunicacao">todos</option>
              <option value="a_comunicar" :selected="d.comunicacao === 'a_comunicar'">falta comunicar</option>
              <option value="comunicado" :selected="d.comunicacao === 'comunicado'">comunicados, sem NF</option>
              <option value="nf_recebida" :selected="d.comunicacao === 'nf_recebida'">com NF recebida</option>
            </select>
          </div>
          <button class="botao secundario">Filtrar</button>
          <a v-if="d.inicio || d.fim" class="botao secundario" :href="`/consignados/empenhos/${e.id_empenho}`">Limpar</a>
          <a class="botao" data-baixar :href="`/consignados/empenhos/${e.id_empenho}/pdf?inicio=${d.inicio || ''}&fim=${d.fim || ''}`">Baixar PDF</a>
        </form>
      </div>
      <p class="pequeno suave" style="margin:.4rem 0 .8rem">
        {{ d.vinculos.length }} material(is) vinculado(s)<template v-if="d.inicio || d.fim"> de {{ f.dataBr(d.inicio) || 'início' }} a {{ f.dataBr(d.fim) || 'hoje' }}</template>.
        A data é a do uso no paciente (débito no empenho).</p>
      <form v-if="d.vinculos.length" method="post" action="/consignados/comunicar/marcar">
        <input type="hidden" name="voltar" :value="urlAtual">
      <div class="tabela-rolagem">
        <table>
          <thead><tr><th></th><th>Produto (descrição AGHU)</th><th>Lote</th><th>Validade</th><th>Nº série</th><th>Prontuário</th><th>Paciente</th>
                     <th>Especialidade</th><th>Unidade</th><th>Quando</th><th>Fornecedor</th><th></th></tr></thead>
          <tbody>
            <tr v-for="v in d.vinculos" :key="v.id_vinculo">
              <td><input v-if="v.status === 'ativo' && !v.tem_nf" type="checkbox" name="id_vinculo" :value="v.id_vinculo"></td>
              <td>{{ v.descricao_aghu }}<br><span class="suave pequeno mono">AGHU {{ v.codigo_aghu || '—' }}<template v-if="v.codigo_consignado"> · consignado {{ v.codigo_consignado }}</template></span></td>
              <td class="mono">{{ v.nLote || '—' }}</td>
              <td>{{ f.dataBr(v.dVal) || '—' }}</td>
              <td class="mono">{{ v.numero_serie || '—' }}</td>
              <td>{{ v.prontuario || '—' }}</td>
              <td>{{ v.paciente || '—' }}<template v-if="v.sala"><br><span class="suave pequeno">sala {{ v.sala }}</span></template></td>
              <td class="pequeno">{{ v.especialidade || '—' }}</td>
              <td class="pequeno">{{ v.unidade_rotulo }}</td>
              <td class="pequeno">{{ f.dataHoraBr(v.data_vinculo) }}</td>
              <td class="pequeno">
                <span :class="['etiqueta', v.situacao_comunicacao === 'nf_recebida' ? 'verde'
                               : (v.situacao_comunicacao === 'comunicado' ? 'azul' : 'amarelo')]"
                >{{ v.rotulo_comunicacao }}</span>
                <template v-if="v.comunicado && v.status !== 'ativo'">
                  <br><span class="etiqueta vermelho pequeno">cancelado depois de comunicado — avise o fornecedor</span>
                </template>
              </td>
              <td>
                <a v-if="v.status === 'ativo' && !v.comunicado" class="botao pequeno secundario"
                   :href="`/consignados/vinculo/${v.id_vinculo}/cancelar`"
                   @click.prevent="cancelar(v)">Cancelar</a>
                <span v-else-if="v.status === 'ativo'" class="suave pequeno">
                  desmarque a comunicação para poder cancelar
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="entre" style="flex-wrap:wrap;gap:.6rem;align-items:flex-end;margin-top:.8rem">
        <div class="campo" style="margin:0;flex:1;min-width:220px">
          <label class="pequeno">Observação <span class="opcional">(opcional)</span></label>
          <input type="text" name="observacao" placeholder="Ex.: e-mail enviado para o representante">
        </div>
        <button class="botao">Marcar como comunicado ao fornecedor</button>
        <button class="botao secundario" name="desmarcar" value="1">Desmarcar</button>
      </div>
      <p class="pequeno suave" style="margin:.5rem 0 0">
        Marcar aqui registra que VOCÊ avisou o fornecedor — o sistema não manda nada.
        Para trabalhar por fornecedor, com a lista pronta para o e-mail, use
        <a href="/consignados/comunicar">Comunicar ao fornecedor</a>.
      </p>
      </form>
      <p v-else class="vazio">{{ d.inicio || d.fim ? 'Nenhum material vinculado neste período.' : 'Nenhum material vinculado a este empenho ainda.' }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, inject } from 'vue';
import CodigosEmpenho from '../../components/opme/CodigosEmpenho.vue';
import { useTela } from '../../composables/useTela';
import { enviarAcao, mensagemDeErro } from '../../services/opme';
import { useAvisoStore } from '../../stores/aviso';

const props = defineProps<{ d: any }>();
const { f } = useTela();
const pagina = inject<any>('opmePagina', null);
const avisos = useAvisoStore();
const e = computed(() => props.d.empenho);
const aghu = computed(() => (e.value.codigos_aghu || []).join(', '));
const urlAtual = computed(() => {
  const p = new URLSearchParams();
  if (props.d.inicio) p.set('inicio', props.d.inicio);
  if (props.d.fim) p.set('fim', props.d.fim);
  if (props.d.comunicacao) p.set('comunicacao', props.d.comunicacao);
  const q = p.toString();
  return `/consignados/empenhos/${e.value.id_empenho}${q ? `?${q}` : ''}`;
});

// A tabela inteira vive dentro do formulário de "marcar como comunicado", e
// formulário dentro de formulário não existe em HTML. Então o cancelamento do
// vínculo é enviado direto para a API pela SPA (com token JWT e envelope).
async function cancelar(v: any) {
  const motivo = window.prompt(
    'Cancelar este vínculo? O saldo do empenho volta e o material volta para "Usos sem empenho".\n\nMotivo (obrigatório):', '');
  if (motivo === null) return;
  if (!motivo.trim()) {
    window.alert('Informe o motivo — ele fica registrado.');
    return;
  }
  const fd = new FormData();
  fd.append('motivo', motivo.trim());
  try {
    const env = await enviarAcao(`/consignados/vinculo/${v.id_vinculo}/cancelar`, fd);
    if (pagina?.tratarResposta) {
      await pagina.tratarResposta(env);
    }
  } catch (err: any) {
    avisos.mostrar({ texto: mensagemDeErro(err), tipo: 'erro' }, false);
  }
}
const titulo = (s: string) => String(s || '').toLowerCase().replace(/(^|\s)\S/g, (c) => c.toUpperCase());
</script>
