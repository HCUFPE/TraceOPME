<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Empenhos</h1>
        <p>Saldo por fornecedor e material consignado.</p>
      </div>
      <div class="acoes">
        <a class="botao" href="/consignados/empenhos/novo">Cadastrar empenho</a>
        <a class="botao secundario" href="/consignados"> Voltar</a>
      </div>
    </div>

    <form method="get" action="/consignados/empenhos" class="cartao">
      <div class="filtros">
        <div class="campo"><label>Fornecedor</label><input type="text" name="fornecedor" :defaultValue="d.fornecedor"></div>
        <div class="campo">
          <label>Situação</label>
          <select name="status">
            <option value="" :selected="!d.status">todos</option>
            <option value="ativo" :selected="d.status === 'ativo'">ativos</option>
            <option value="encerrado" :selected="d.status === 'encerrado'">encerrados</option>
          </select>
        </div>
        <div class="campo">
          <label>Uso</label>
          <select name="uso">
            <option value="" :selected="!d.uso">todos</option>
            <option value="com_uso" :selected="d.uso === 'com_uso'">com uso</option>
            <option value="sem_uso" :selected="d.uso === 'sem_uso'">sem uso nenhum</option>
            <option value="parados" :selected="d.uso === 'parados'">parados há mais de {{ d.parado_dias || 90 }} dias</option>
          </select>
        </div>
        <div class="campo"><label>Cód. consignado, AGHU, material ou número</label><input type="text" name="termo" :defaultValue="d.termo"></div>
        <button class="botao">Filtrar</button>
      </div>
    </form>

    <div class="cartao">
      <div v-if="d.empenhos?.length" class="tabela-rolagem">
        <table>
          <!-- v18.73 — item 1b: dez colunas não cabiam na tela e a tabela
               ganhava barra de rolagem horizontal. O que sobrava era repetição:
               "Valor do saldo" é o saldo vezes o unitário, "Situação" cabe como
               etiqueta sob o número, e a coluna do botão "Abrir" existia só
               para o botão — agora o número é o link. Sete colunas, sem barra. -->
          <thead><tr><th style="width:9%">Nº</th><th style="width:16%">Fornecedor</th>
                     <th style="width:15%">Códigos</th><th>Material</th>
                     <th style="width:14%">Vigência</th><th style="width:11%">Último uso</th>
                     <th class="num" style="width:15%">Saldo</th></tr></thead>
          <tbody>
            <tr v-for="e in d.empenhos" :key="e.id_empenho">
              <td class="mono">
                <a :href="`/consignados/empenhos/${e.id_empenho}`">{{ e.identificacao || e.numero }}</a>
                <br><span :class="['etiqueta', e.status === 'ativo' ? 'verde' : 'cinza']">{{ titulo(e.status) }}</span>
              </td>
              <td>{{ e.fornecedor }}</td>
              <td><CodigosEmpenho :e="e" /></td>
              <td>{{ e.material }}
                <template v-if="e.no_limite"><br><span class="etiqueta vermelho pequeno">{{ e.saldo === 0 ? 'SEM SALDO' : 'limite de segurança — pedir mais empenho' }}</span></template></td>
              <td class="pequeno">
                <template v-if="e.vigencia_inicio || e.vigencia_fim">{{ f.dataBr(e.vigencia_inicio) || '…' }} a {{ f.dataBr(e.vigencia_fim) || '…' }}</template>
                <template v-else>{{ f.dataBr(e.data_empenho) || '—' }}</template>
                <template v-if="e.vigencia === 'vencida'"><br><span class="etiqueta vermelho">vigência vencida</span></template>
                <template v-else-if="e.vigencia === 'futura'"><br><span class="etiqueta cinza">ainda não vigente</span></template>
                <template v-if="e.numero_pregao || e.numero_registro"><br><span class="suave"><template v-if="e.numero_pregao">Pregão {{ e.numero_pregao }}</template><template v-if="e.numero_registro"> · Reg. {{ e.numero_registro }}</template></span></template>
              </td>
              <td class="pequeno">
                <template v-if="e.ultimo_uso">
                  {{ f.dataBr(String(e.ultimo_uso).slice(0, 10)) }}
                  <template v-if="e.parado"><br><span class="etiqueta cinza">parado</span></template>
                  <template v-if="e.a_comunicar"><br><a class="etiqueta amarelo"
                      :href="`/consignados/empenhos/${e.id_empenho}?comunicacao=a_comunicar`"
                    >{{ e.a_comunicar }} a comunicar</a></template>
                </template>
                <span v-else class="suave">nunca usado</span>
              </td>
              <td class="num">
                <div class="barra-trilho">
                  <div :class="['barra-preenchida', e.no_limite ? 'vermelho' : (e.percentual_usado >= 60 ? 'amarelo' : 'verde')]"
                       :style="{ width: `${e.percentual_usado}%` }"></div>
                </div>
                <span class="pequeno">{{ e.saldo }} de {{ e.quantidade_total }} · limite {{ e.limite }}</span>
                <br><span class="pequeno suave">{{ f.moeda(e.valor_saldo) }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="vazio">Nenhum empenho encontrado com os filtros atuais.</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import CodigosEmpenho from '../../components/opme/CodigosEmpenho.vue';
import { useTela } from '../../composables/useTela';

defineProps<{ d: any }>();
const { f } = useTela();
const titulo = (s: string) => String(s || '').toLowerCase().replace(/(^|\s)\S/g, (c) => c.toUpperCase());
</script>
