<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Ciclo do consignado</h1>
        <p>Do uso no paciente até a nota fiscal de compra. Prazos: comunicar em
           {{ d.prazos.comunicar }} dias, nota em {{ d.prazos.nf }} dias
           (editáveis em <a href="/indicadores/metas">Metas</a>).</p>
      </div>
      <div class="acoes">
        <!-- data-baixar: sem isso o roteador do app trata o link como navegação
             de tela e o PDF nunca chega ao navegador (ver PaginaOpme.aoClicar). -->
        <a class="botao secundario" data-baixar :href="urlPdf">Relatório de pendências</a>
        <a class="botao secundario" href="/consignados"> Voltar</a>
      </div>
    </div>

    <!-- as três etapas -->
    <div class="cartoes-acao">
      <a v-for="r in d.resumo" :key="r.etapa"
         :class="['acao-card', 'cor-roxo', { alta: r.atrasados }]"
         :href="`/consignados/ciclo?etapa=${r.etapa}`">
        <h3>{{ r.rotulo }}</h3>
        <div class="numero">{{ r.quantidade }}</div>
        <p class="rotulo">
          <template v-if="r.atrasados"><strong>{{ r.atrasados }} fora do prazo</strong> · </template>
          <template v-if="r.dias_medio !== null">parados em média {{ r.dias_medio }} dias, o maior há {{ r.dias_maior }}</template>
          <template v-else>nada parado aqui</template>
        </p>
      </a>
    </div>

    <!-- os tempos -->
    <div class="cartao">
      <h2>Quanto tempo leva cada etapa</h2>
      <p class="pequeno suave">Média dos que já passaram por ela. Em dias corridos.</p>
      <div class="tabela-rolagem">
        <table>
          <thead><tr><th>Etapa</th><th class="num">Média</th><th>Prazo</th></tr></thead>
          <tbody>
            <tr>
              <td>Uso no paciente → comunicação ao fornecedor</td>
              <td class="num">{{ dias(d.tempos.uso_ate_comunicacao) }}</td>
              <td class="pequeno">{{ d.prazos.comunicar }} dias</td>
            </tr>
            <tr>
              <td>Comunicação → nota fiscal recebida</td>
              <td class="num">{{ dias(d.tempos.comunicacao_ate_nf) }}</td>
              <td class="pequeno">{{ d.prazos.nf }} dias</td>
            </tr>
            <tr>
              <td><strong>Processo inteiro</strong> (uso → nota fiscal)</td>
              <td class="num"><strong>{{ dias(d.tempos.processo_inteiro) }}</strong></td>
              <td class="pequeno">{{ d.prazos.comunicar + d.prazos.nf }} dias</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <form method="get" action="/consignados/ciclo" class="cartao">
      <div class="filtros">
        <div class="campo"><label>De</label><input type="date" name="inicio" :defaultValue="d.inicio"></div>
        <div class="campo"><label>Até</label><input type="date" name="fim" :defaultValue="d.fim"></div>
        <div class="campo">
          <label>Fornecedor</label>
          <select name="fornecedor">
            <option value="" :selected="!d.fornecedor">todos</option>
            <option v-for="f in d.fornecedores" :key="f" :value="f" :selected="d.fornecedor === f">{{ f }}</option>
          </select>
        </div>
        <div class="campo">
          <label>Etapa</label>
          <select name="etapa">
            <option value="" :selected="!d.etapa">todas</option>
            <option v-for="(rotulo, chave) in d.etapas" :key="chave" :value="chave"
                    :selected="d.etapa === chave">{{ rotulo }}</option>
          </select>
        </div>
        <div class="campo">
          <label class="pequeno">Mostrar só</label>
          <label class="pequeno"><input type="checkbox" name="atrasados" value="1"
            :checked="d.so_atrasados"> fora do prazo ({{ d.atrasados }})</label>
          <label class="pequeno"><input type="checkbox" name="com_ocorrencia" value="1"
            :checked="d.so_com_ocorrencia"> com ocorrência ({{ d.com_ocorrencia }})</label>
        </div>
        <button class="botao">Filtrar</button>
      </div>
    </form>

    <div v-if="!d.linhas.length" class="cartao">
      <p class="vazio">Nada com esses filtros.</p>
    </div>

    <div v-else class="cartao">
      <h2>{{ d.linhas.length }} material(is)</h2>
      <p class="pequeno suave">Quem está esperando há mais tempo vem primeiro.</p>
      <div class="tabela-rolagem">
        <table>
          <thead><tr><th>Fornecedor</th><th>Material</th><th>Paciente</th><th>Usado em</th>
                     <th>Etapa</th><th class="num">Parado</th><th>NF</th>
                     <th>Ocorrência</th><th></th></tr></thead>
          <tbody>
            <tr v-for="v in d.linhas" :key="v.id_vinculo">
              <td class="pequeno">{{ v.fornecedor || '—' }}</td>
              <td class="pequeno">{{ v.descricao_hc }}<br>
                <span class="suave mono">AGHU {{ v.codigo_aghu || '—' }} · lote {{ v.nLote || '—' }}</span></td>
              <td class="pequeno">{{ v.paciente || '—' }}<br>
                <span class="suave">{{ v.prontuario || '' }}</span></td>
              <td class="pequeno">{{ f.dataBr(String(v.data_vinculo).slice(0, 10)) }}</td>
              <td class="pequeno">{{ v.etapa_rotulo }}</td>
              <td class="num">
                <span v-if="v.dias_parado !== null" :class="['etiqueta', cor(v.situacao)]"
                >{{ v.dias_parado }} d</span>
                <span v-else class="suave">—</span>
              </td>
              <td class="pequeno mono">{{ v.nf_numero || '—' }}</td>
              <td class="pequeno">
                <template v-if="v.ocorrencia">
                  <span class="etiqueta vermelho">{{ v.ocorrencia.tipo_rotulo }}</span>
                  <br><span class="suave">há {{ v.ocorrencia.dias_aberta }} dias</span>
                  <template v-if="v.ocorrencia.descricao"><br><span class="suave">{{ v.ocorrencia.descricao }}</span></template>
                </template>
                <span v-else class="suave">—</span>
              </td>
              <td>
                <button v-if="v.etapa !== 'concluido'" type="button" class="botao pequeno secundario"
                        @click="abrir = abrir === v.id_vinculo ? '' : v.id_vinculo">
                  {{ v.ocorrencia ? 'Resolver' : 'Registrar problema' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- o formulário da ocorrência, fora da tabela -->
      <template v-for="v in d.linhas" :key="`oc-${v.id_vinculo}`">
        <div v-if="abrir === v.id_vinculo" class="cartao" style="margin-top:.8rem">
          <h3 style="margin-top:0">{{ v.descricao_hc }}</h3>
          <p class="pequeno suave">{{ v.fornecedor }} · {{ v.paciente || 'sem paciente' }}</p>

          <form v-if="v.ocorrencia" method="post" action="/consignados/ciclo/ocorrencia/resolver">
            <input type="hidden" name="voltar" :value="urlAtual">
            <input type="hidden" name="id_ocorrencia" :value="v.ocorrencia.id_ocorrencia">
            <p class="pequeno">
              Aberta há {{ v.ocorrencia.dias_aberta }} dias:
              <strong>{{ v.ocorrencia.tipo_rotulo }}</strong>
              <template v-if="v.ocorrencia.descricao"> — {{ v.ocorrencia.descricao }}</template>
            </p>
            <div class="entre" style="gap:.6rem;align-items:flex-end;flex-wrap:wrap">
              <div class="campo" style="margin:0;flex:1;min-width:240px">
                <label class="pequeno">Como foi resolvido</label>
                <input type="text" name="resolucao" placeholder="Ex.: representante confirmou o envio da NF">
              </div>
              <button class="botao">Resolver</button>
            </div>
          </form>

          <form v-else method="post" action="/consignados/ciclo/ocorrencia">
            <input type="hidden" name="voltar" :value="urlAtual">
            <input type="hidden" name="id_vinculo" :value="v.id_vinculo">
            <div class="entre" style="gap:.6rem;align-items:flex-end;flex-wrap:wrap">
              <div class="campo" style="margin:0;min-width:220px">
                <label class="pequeno">O que travou</label>
                <select name="tipo" required>
                  <option value="">escolha</option>
                  <option v-for="(rotulo, chave) in d.tipos_ocorrencia" :key="chave" :value="chave">{{ rotulo }}</option>
                </select>
              </div>
              <div class="campo" style="margin:0;flex:1;min-width:240px">
                <label class="pequeno">Detalhe <span class="opcional">(opcional)</span></label>
                <input type="text" name="descricao" placeholder="Ex.: cobrado por e-mail dia 10, sem retorno">
              </div>
              <button class="botao">Registrar</button>
            </div>
          </form>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue';
import { useTela } from '../../composables/useTela';

const props = defineProps<{ d: any }>();
const { f } = useTela();
const abrir = ref('');

function dias(valor: number | null) {
  return valor === null || valor === undefined ? '—' : `${valor} dias`;
}

function cor(situacao: string) {
  return situacao === 'vermelho' ? 'vermelho' : (situacao === 'amarelo' ? 'amarelo' : 'verde');
}

const urlAtual = computed(() => {
  const p = new URLSearchParams();
  for (const chave of ['inicio', 'fim', 'fornecedor', 'etapa']) {
    if (props.d[chave]) p.set(chave, props.d[chave]);
  }
  if (props.d.so_atrasados) p.set('atrasados', '1');
  if (props.d.so_com_ocorrencia) p.set('com_ocorrencia', '1');
  const q = p.toString();
  return `/consignados/ciclo${q ? `?${q}` : ''}`;
});

const urlPdf = computed(() => urlAtual.value.replace('/consignados/ciclo', '/consignados/ciclo/pdf'));
</script>
