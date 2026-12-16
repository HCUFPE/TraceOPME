<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Conferência das etiquetas</h1>
        <p>Para cada peça em circulação, o sistema faz a pergunta que a sala faz no
           procedimento: bipando o código gravado nesta peça, ele acha esta peça?
           Nada é alterado aqui.</p>
      </div>
      <div class="acoes">
        <a class="botao secundario" href="/admin">← Voltar</a>
      </div>
    </div>

    <div class="cartao">
      <h2 style="margin-top:0">
        {{ d.com_problema
           ? `${d.com_problema} de ${d.conferidas} peças precisam de atenção`
           : `As ${d.conferidas} peças em circulação são achadas pelo próprio código` }}
      </h2>
      <table style="margin-top:.6rem">
        <tbody>
          <tr v-for="(n, chave) in d.contagem" :key="chave">
            <td class="num" style="width:5rem">
              <span :class="['etiqueta', n ? 'amarelo' : 'verde']">{{ n }}</span>
            </td>
            <td>{{ d.rotulos[chave] }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="!d.com_problema" class="pequeno suave" style="margin:.6rem 0 0">
        Vale rodar depois de uma carga grande de nota fiscal — é quando cadastros
        estranhos entram em bloco.
      </p>
    </div>

    <div v-if="d.escolha_por_validade?.length" class="cartao">
      <h2>Onde o bipe escolhe pela validade</h2>
      <p class="pequeno suave">
        Nestes códigos a própria embalagem não distingue os lotes — é o caso do QR do
        manual do fabricante, quando é o único código da caixa. O bipe acha o material e
        escolhe a peça de validade mais próxima, como faz o estoque. Está certo assim;
        é só onde conferir o lote na embalagem importa mais.
      </p>
      <div class="tabela-rolagem">
        <table>
          <thead><tr><th>AGHU</th><th>Material</th><th>Código</th>
                     <th class="num">Peças</th><th>Lotes</th></tr></thead>
          <tbody>
            <tr v-for="g in d.escolha_por_validade" :key="g.codigo">
              <td class="mono">{{ g.codigo_aghu || '—' }}</td>
              <td class="pequeno">{{ g.xProd }}</td>
              <td class="mono pequeno">{{ g.codigo }}</td>
              <td class="num">{{ g.pecas }}</td>
              <td class="mono pequeno">{{ g.lotes.join(', ') }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="d.achados?.length" class="cartao">
      <h2>O que conferir</h2>
      <p class="pequeno suave">
        Corrija em <a href="/almoxarifado/correcoes">Corrigir cadastro</a>.
        Na dúvida sobre qual código usar: o da embalagem que a sala vai bipar.
      </p>
      <div class="tabela-rolagem">
        <table>
          <thead><tr><th>AGHU</th><th>Material</th><th>Código gravado</th><th>Lote</th>
                     <th>Situação</th><th>Farmácia</th><th>O que está errado</th></tr></thead>
          <tbody>
            <tr v-for="a in d.achados" :key="a.id_unidade">
              <td class="mono">{{ a.codigo_aghu || '—' }}</td>
              <td class="pequeno">{{ a.xProd }}</td>
              <td class="mono pequeno">{{ a.codigo_barras }}</td>
              <td class="mono pequeno">{{ a.nLote || '—' }}</td>
              <td class="pequeno">{{ f.rotuloStatus(a.status) }}</td>
              <td class="pequeno">{{ a.farmacia ? f.rotuloUnidade(a.farmacia) : '—' }}</td>
              <td class="pequeno">
                <span v-for="r in a.rotulos" :key="r" class="etiqueta amarelo"
                      style="display:block;margin-bottom:.2rem">{{ r }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="d.truncado" class="pequeno suave" style="margin-top:.6rem">
        Mostrando os primeiros {{ d.achados.length }}. Corrija estes e rode de novo.
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useTela } from '../../composables/useTela';

defineProps<{ d: any }>();
const { f } = useTela();
</script>
