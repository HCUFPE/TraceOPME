<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Mudanças na programação</h1>
        <p>
          Acompanhamento de inclusões, saídas e trocas de pacientes em relação à baseline semanal
          (segunda a sexta). {{ d.unidade_rotulo }}: {{ d.regra_fechamento }}.
        </p>
      </div>
    </div>

    <AbasIndicadores :unidade="d.unidade" atual="programacao" :inicio="d.inicio" :fim="d.fim" />

    <div v-if="!d.aghu_configurado" class="aviso erro" style="margin-bottom:1rem">
      O banco do AGHU (<span class="mono">POSTGRES_DSN</span>) não está configurado neste servidor.
      Sem essa conexão não é possível capturar a baseline nem consultar mudanças.
    </div>

    <div class="cartao">
      <div class="entre" style="flex-wrap:wrap;gap:.8rem;align-items:flex-end">
        <form method="get" action="/indicadores/programacao"
              style="display:flex;gap:.6rem;align-items:flex-end;flex-wrap:wrap">
          <div class="campo" style="margin:0">
            <label>Unidade</label>
            <select name="unidade">
              <option v-for="u in d.unidades_opcoes" :key="u.chave" :value="u.chave"
                      :selected="u.chave === d.unidade">{{ u.rotulo }}</option>
            </select>
          </div>
          <div class="campo" style="margin:0">
            <label>Semana (seg a sex)</label>
            <input type="date" name="semana" :defaultValue="d.semana_inicio">
          </div>
          <button class="botao secundario">Ver semana</button>
          <a class="botao secundario"
             :href="`/indicadores/programacao?semana=${d.semana_atual.inicio}&unidade=${encodeURIComponent(d.unidade)}`">
            Semana atual
          </a>
          <a class="botao secundario"
             :href="`/indicadores/programacao?semana=${d.proxima_semana.inicio}&unidade=${encodeURIComponent(d.unidade)}`">
            Próxima semana
          </a>
        </form>

        <div style="display:flex;gap:.5rem;flex-wrap:wrap;align-items:center">
          <form v-if="d.baseline" method="post" action="/indicadores/programacao/comparar" style="margin:0">
            <input type="hidden" name="semana" :value="d.semana_inicio">
            <input type="hidden" name="unidade" :value="d.unidade">
            <button class="botao" :disabled="!d.aghu_configurado">Consultar mudanças no AGHU agora</button>
          </form>
          <form v-else method="post" action="/indicadores/programacao/baseline" style="margin:0">
            <input type="hidden" name="semana" :value="d.semana_inicio">
            <input type="hidden" name="unidade" :value="d.unidade">
            <button class="botao" :disabled="!d.aghu_configurado">Capturar baseline do AGHU agora</button>
          </form>
          <a v-if="d.baseline" class="botao secundario" data-baixar
             :href="`/indicadores/programacao/exportar?semana=${d.semana_inicio}&unidade=${encodeURIComponent(d.unidade)}`">
            Exportar CSV
          </a>
        </div>
      </div>

      <div style="margin-top:.8rem;padding-top:.7rem;border-top:1px solid var(--borda, #e2e8f0)">
        <div v-if="d.baseline" class="entre" style="flex-wrap:wrap;gap:.5rem;align-items:center">
          <div class="pequeno">
            <span class="etiqueta verde">Baseline fechada</span>
            <strong>{{ d.unidade_rotulo }}</strong> · semana de
            <strong>{{ f.dataBr(d.semana_inicio) }} a {{ f.dataBr(d.semana_fim) }}</strong> ·
            fechada em <strong>{{ f.dataHoraBr(d.baseline.fechada_em) }}</strong>
            ({{ d.baseline.origem === 'automatica' ? 'fechamento automático' : `manual por ${d.baseline.fechada_por}` }}) ·
            <strong>{{ d.baseline.total_itens }}</strong> procedimento(s) na baseline.
            <template v-if="d.baseline.ultima_consulta_em">
              <br><span class="suave">Última comparação com o AGHU: {{ f.dataHoraBr(d.baseline.ultima_consulta_em) }}</span>
            </template>
          </div>
          <form method="post" action="/indicadores/programacao/baseline" style="margin:0"
                data-confirmar="Substituir a baseline desta semana pela programação atual do AGHU? O retrato anterior e o histórico de checagens desta semana serão substituídos.">
            <input type="hidden" name="semana" :value="d.semana_inicio">
            <input type="hidden" name="unidade" :value="d.unidade">
            <input type="hidden" name="substituir" value="1">
            <button class="botao secundario pequeno" :disabled="!d.aghu_configurado">Recapturar baseline</button>
          </form>
        </div>
        <div v-else class="aviso pequeno" style="margin:0">
          Nenhuma baseline congelada para <strong>{{ d.unidade_rotulo }}</strong> na semana de
          <strong>{{ f.dataBr(d.semana_inicio) }} a {{ f.dataBr(d.semana_fim) }}</strong>.
          Fechamento automático previsto para <strong>{{ f.dataHoraBr(d.fechamento_previsto) }}</strong>
          ({{ d.regra_fechamento }}). Se quiser começar a monitorar agora, clique em
          <strong>Capturar baseline do AGHU agora</strong>.
        </div>
      </div>
    </div>

    <template v-if="d.baseline && d.kpis">
      <div class="grade grade-4" style="margin-bottom:1rem">
        <div class="cartao">
          <div class="numero">{{ d.kpis.total_baseline }}</div>
          <div class="rotulo">programados na baseline</div>
        </div>
        <div class="cartao">
          <div class="numero">{{ d.kpis.total_atual }}</div>
          <div class="rotulo">atuais no AGHU</div>
        </div>
        <div class="cartao">
          <div class="numero">{{ d.kpis.aderencia_pct.toFixed(1).replace('.', ',') }}%</div>
          <div class="rotulo">aderência ({{ d.kpis.mantidos }} mantidos)</div>
        </div>
        <div class="cartao">
          <div class="numero">{{ d.kpis.total_mudancas }}</div>
          <div class="rotulo">mudanças totais ({{ d.kpis.taxa_alteracao_pct.toFixed(1).replace('.', ',') }}% alteração)</div>
        </div>
      </div>

      <div class="grade grade-4" style="margin-bottom:1.2rem">
        <div class="cartao" style="border-left:4px solid #d97706">
          <div class="numero">{{ d.kpis.trocados }}</div>
          <div class="rotulo">troca(s) de paciente</div>
        </div>
        <div class="cartao" style="border-left:4px solid #dc2626">
          <div class="numero">{{ d.kpis.sairam }}</div>
          <div class="rotulo">paciente(s) saíram</div>
        </div>
        <div class="cartao" style="border-left:4px solid #2563eb">
          <div class="numero">{{ d.kpis.incluidos }}</div>
          <div class="rotulo">paciente(s) incluídos</div>
        </div>
        <div class="cartao" style="border-left:4px solid #7c3aed">
          <div class="numero">{{ d.kpis.remanejados }}</div>
          <div class="rotulo">remanejado(s) (dia/sala)</div>
        </div>
      </div>

      <div class="grade grade-2" style="margin-bottom:1rem">
        <div class="cartao">
          <h2>Mudanças por dia (segunda a sexta)</h2>
          <div class="tabela-rolagem">
            <table>
              <thead>
                <tr>
                  <th>Dia</th><th class="num">Baseline</th><th class="num">Atual</th>
                  <th class="num">Trocas</th><th class="num">Saíram</th>
                  <th class="num">Incluídos</th><th class="num">Remanej.</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="dia in d.por_dia" :key="dia.data">
                  <td><strong>{{ dia.dia_semana }}</strong> <span class="suave pequeno">{{ f.dataBr(dia.data) }}</span></td>
                  <td class="num">{{ dia.baseline }}</td>
                  <td class="num">{{ dia.atual }}</td>
                  <td class="num"><span v-if="dia.trocou" class="etiqueta amarelo">{{ dia.trocou }}</span><span v-else class="suave">0</span></td>
                  <td class="num"><span v-if="dia.saiu" class="etiqueta vermelho">{{ dia.saiu }}</span><span v-else class="suave">0</span></td>
                  <td class="num"><span v-if="dia.incluido" class="etiqueta azul">{{ dia.incluido }}</span><span v-else class="suave">0</span></td>
                  <td class="num"><span v-if="dia.remanejado" class="etiqueta cinza">{{ dia.remanejado }}</span><span v-else class="suave">0</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="cartao">
          <h2>Mudanças por especialidade</h2>
          <div v-if="d.por_especialidade?.length" class="tabela-rolagem">
            <table>
              <thead>
                <tr>
                  <th>Especialidade</th><th class="num">Mantidos</th>
                  <th class="num">Trocas</th><th class="num">Saíram</th>
                  <th class="num">Incluídos</th><th class="num">Remanej.</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="esp in d.por_especialidade" :key="esp.especialidade">
                  <td class="pequeno">{{ f.especialidade(esp.especialidade) }}</td>
                  <td class="num">{{ esp.mantido }}</td>
                  <td class="num"><span v-if="esp.trocou" class="etiqueta amarelo">{{ esp.trocou }}</span><span v-else class="suave">0</span></td>
                  <td class="num"><span v-if="esp.saiu" class="etiqueta vermelho">{{ esp.saiu }}</span><span v-else class="suave">0</span></td>
                  <td class="num"><span v-if="esp.incluido" class="etiqueta azul">{{ esp.incluido }}</span><span v-else class="suave">0</span></td>
                  <td class="num"><span v-if="esp.remanejado" class="etiqueta cinza">{{ esp.remanejado }}</span><span v-else class="suave">0</span></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else class="vazio">Sem procedimentos registrados nesta semana.</p>
        </div>
      </div>

      <div class="cartao">
        <div class="entre" style="flex-wrap:wrap;gap:.6rem;align-items:center;margin-bottom:.7rem">
          <h2 style="margin:0">Detalhamento da programação ({{ d.itens.length }})</h2>
          <div style="display:flex;gap:.35rem;flex-wrap:wrap">
            <a v-for="op in FILTROS_TIPO" :key="op.chave"
               :href="`/indicadores/programacao?semana=${d.semana_inicio}&unidade=${encodeURIComponent(d.unidade)}&tipo=${op.chave}`"
               :class="['botao', 'pequeno', d.tipo === op.chave ? '' : 'secundario']">
              {{ op.rotulo }}
            </a>
          </div>
        </div>

        <div v-if="d.itens?.length" class="tabela-rolagem">
          <table>
            <thead>
              <tr>
                <th>Data</th><th>Sala / Hora</th><th>Situação</th>
                <th>Paciente / Prontuário</th><th>Especialidade</th>
                <th>Procedimento</th><th>Médico</th><th>Detalhe</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(it, idx) in d.itens" :key="idx">
                <td class="pequeno" style="white-space:nowrap">
                  <strong>{{ it.dia_semana }}</strong><br>{{ f.dataBr(it.data_cirurgia) }}
                </td>
                <td class="pequeno" style="white-space:nowrap">
                  sala {{ it.sala }}<template v-if="it.hora_inicio"><br>{{ it.hora_inicio }}</template>
                </td>
                <td class="pequeno" style="white-space:nowrap">
                  <span :class="['etiqueta', corTipo(it.tipo)]">{{ it.rotulo }}</span>
                </td>
                <td class="pequeno">
                  <template v-if="it.tipo === 'trocou'">
                    <div><span class="etiqueta vermelho">Saiu</span> <strong>{{ it.anterior?.prontuario }}</strong> · {{ it.anterior?.paciente || '—' }}</div>
                    <div style="margin-top:.25rem"><span class="etiqueta azul">Entrou</span> <strong>{{ it.atual?.prontuario }}</strong> · {{ it.atual?.paciente || '—' }}</div>
                  </template>
                  <template v-else>
                    <strong>{{ it.prontuario }}</strong><br>{{ it.paciente || '—' }}
                  </template>
                </td>
                <td class="pequeno">{{ f.especialidade(it.especialidade) }}</td>
                <td class="pequeno" style="max-width:17rem">
                  <template v-if="it.tipo === 'trocou'">
                    <div class="suave"><s>{{ it.anterior?.procedimento || '—' }}</s></div>
                    <div>{{ it.atual?.procedimento || '—' }}</div>
                  </template>
                  <template v-else>{{ it.procedimento || '—' }}</template>
                </td>
                <td class="pequeno">
                  <template v-if="it.tipo === 'trocou'">
                    <div class="suave"><s>{{ it.anterior?.medico || '—' }}</s></div>
                    <div>{{ it.atual?.medico || '—' }}</div>
                  </template>
                  <template v-else>{{ it.medico || '—' }}</template>
                </td>
                <td class="pequeno suave">{{ it.detalhe || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="vazio">Nenhum item encontrado com este filtro.</p>
      </div>

      <div class="cartao" v-if="d.checagens?.length">
        <details>
          <summary style="cursor:pointer;font-weight:600">
            Histórico de verificações desta semana ({{ d.checagens.length }})
          </summary>
          <div class="tabela-rolagem" style="margin-top:.6rem">
            <table>
              <thead>
                <tr>
                  <th>Quando</th><th>Consultado por</th><th class="num">Atual</th>
                  <th class="num">Mantidos</th><th class="num">Trocas</th>
                  <th class="num">Saíram</th><th class="num">Incluídos</th>
                  <th class="num">Remanej.</th><th class="num">Aderência</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in d.checagens" :key="c.id_checagem">
                  <td class="pequeno">{{ f.dataHoraBr(c.quando) }}</td>
                  <td class="pequeno">{{ c.usuario || '—' }}</td>
                  <td class="num">{{ c.total_atual }}</td>
                  <td class="num">{{ c.mantidos }}</td>
                  <td class="num">{{ c.trocados }}</td>
                  <td class="num">{{ c.sairam }}</td>
                  <td class="num">{{ c.incluidos }}</td>
                  <td class="num">{{ c.remanejados }}</td>
                  <td class="num"><strong>{{ Number(c.aderencia_pct).toFixed(1).replace('.', ',') }}%</strong></td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </div>
    </template>

    <div class="cartao" v-if="d.historico?.length">
      <h2>Semanas monitoradas ({{ d.unidade_rotulo }})</h2>
      <div class="tabela-rolagem">
        <table>
          <thead>
            <tr>
              <th>Semana</th><th>Fechamento</th><th>Origem</th>
              <th class="num">Baseline</th><th class="num">Últimas mudanças</th>
              <th class="num">Aderência</th><th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="h in d.historico" :key="h.id_baseline">
              <td><strong>{{ f.dataBr(h.semana_inicio) }} a {{ f.dataBr(h.semana_fim) }}</strong></td>
              <td class="pequeno">{{ f.dataHoraBr(h.fechada_em) }}</td>
              <td class="pequeno">
                <span :class="['etiqueta', h.origem === 'automatica' ? 'verde' : 'cinza']">
                  {{ h.origem === 'automatica' ? 'automática' : 'manual' }}
                </span>
              </td>
              <td class="num">{{ h.total_itens }}</td>
              <td class="num">{{ h.ultimas_mudancas ?? 0 }}</td>
              <td class="num">{{ h.ultima_aderencia != null ? Number(h.ultima_aderencia).toFixed(1).replace('.', ',') + '%' : '—' }}</td>
              <td>
                <a class="botao pequeno secundario"
                   :href="`/indicadores/programacao?semana=${h.semana_inicio}&unidade=${encodeURIComponent(h.unidade)}`">
                  Abrir
                </a>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import AbasIndicadores from '../../components/opme/indicadores/AbasIndicadores.vue';
import { useTela } from '../../composables/useTela';

defineProps<{ d: any }>();
const { f } = useTela();

const FILTROS_TIPO = [
  { chave: '', rotulo: 'Todos' },
  { chave: 'mudancas', rotulo: 'Só mudanças' },
  { chave: 'trocou', rotulo: 'Trocou paciente' },
  { chave: 'saiu', rotulo: 'Saiu' },
  { chave: 'incluido', rotulo: 'Incluído' },
  { chave: 'remanejado', rotulo: 'Remanejado' },
  { chave: 'mantido', rotulo: 'Mantido' },
];

function corTipo(tipo: string): string {
  if (tipo === 'trocou') return 'amarelo';
  if (tipo === 'saiu') return 'vermelho';
  if (tipo === 'incluido') return 'azul';
  if (tipo === 'remanejado') return 'cinza';
  return 'verde';
}
</script>
