-- Paciente pelo prontuário (consulta de leitura).
-- Camila (29/11/2026): "quando digitar o prontuário, já trazer o nome da pessoa."
-- Traz SÓ o que a tela usa. A consulta original dela também devolvia nome da
-- mãe, nome do pai, sexo e cor; nada disso é necessário para preencher o nome,
-- e dado de paciente que não se usa é dado que não deve sair do AGHU.
-- Parâmetro: $1 = prontuário.
SELECT prontuario, nome, dt_nascimento
  FROM agh.aip_pacientes
 WHERE prontuario = $1::integer
 LIMIT 1;
