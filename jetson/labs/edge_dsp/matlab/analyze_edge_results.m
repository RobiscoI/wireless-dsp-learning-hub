function summary = analyze_edge_results(rootDir)
% analyze_edge_results  Jetson(04장 서버)이 남긴 result.json·psd.csv를 MATLAB에서 분석하고 그래프로 남긴다.
%
%   사용:  addpath('labs/edge_dsp/matlab');  analyze_edge_results('output')
%   입력:  rootDir 아래의 run-*/ 폴더마다 client.py가 저장한 result.json과 psd.csv
%          (Jetson에서 만든 output 폴더를 PC로 복사해 두면 네트워크 없이 분석할 수 있습니다)
%   출력:  rootDir/analysis/ 에 그림 3장(PNG)과 summary.csv, 함수 반환값 summary
%   요구:  기준 MATLAB R2026b, 기본 함수만 사용 (Toolbox 불필요). 옛 릴리스(R2016b 이상)에서도 동작하도록
%          subplot·print·dlmread만 쓰고 tiledlayout·exportgraphics·readmatrix는 쓰지 않는다.

if nargin < 1, rootDir = 'output'; end
runs = dir(fullfile(rootDir, 'run-*'));
runs = runs([runs.isdir]);
assert(~isempty(runs), '%s 아래에 run-*/ 폴더가 없습니다', rootDir);
outDir = fullfile(rootDir, 'analysis');
if ~exist(outDir, 'dir'), mkdir(outDir); end

% ---- 1. 실행마다 result.json 읽기: 시간과 수치 지표를 표로 모은다 -------------------
nRun = numel(runs);
proc = zeros(nRun, 1); rtt = zeros(nRun, 1); peakHz = zeros(nRun, 2); meanPow = zeros(nRun, 2);
for r = 1:nRun
    txt = fileread(fullfile(rootDir, runs(r).name, 'result.json'));
    res = jsondecode(txt);                      % 구조체: seq, channels, n, fs_hz, results(ch), processing_ms, roundtrip_ms
    proc(r) = res.processing_ms;
    rtt(r) = res.roundtrip_ms;
    for ch = 1:2
        peakHz(r, ch) = res.results(ch).peak_hz;
        meanPow(r, ch) = res.results(ch).mean_power;
    end
end
fs = res.fs_hz; N = res.n;

% ---- 2. 마지막 실행의 psd.csv를 MATLAB 정답과 겹쳐 그린다 ----------------------------
csvFile = fullfile(rootDir, runs(end).name, 'psd.csv');
data = dlmread(csvFile, ',', 1, 0);              % 1행(헤더)은 건너뜀: [주파수, 채널0 PSD, 채널1 PSD]
fCsv = data(:, 1); psdJetson = data(:, 2:3);
% client.py와 같은 입력(3 kHz A=1, -6 kHz A=0.5)을 다시 만들어 PSD를 계산 (양측, 직사각 창, 단위 전력/Hz)
n = 0:N-1;
x = [exp(1j*2*pi*3000*n/fs); 0.5*exp(-1j*2*pi*6000*n/fs)];
x = double(single(real(x))) + 1j*double(single(imag(x)));   % 선 위에서 float32로 양자화된 값을 기준으로
psdRef = fftshift(abs(fft(x, [], 2)).^2 / (fs*N), 2).';     % N x 2
fRef = (-N/2:N/2-1)' * fs / N;
assert(max(abs(fRef - fCsv)) < 1e-9, 'psd.csv의 주파수 축이 예상과 다릅니다');
err = psdJetson - psdRef;
maxErr = max(abs(err));                                      % 채널별 최대 절대 오차 (전력/Hz)
toDb = @(p) 10*log10(max(p, 1e-15));

fig1 = figure('Name', 'PSD: Jetson vs MATLAB', 'Color', 'w');
for ch = 1:2
    subplot(2, 1, ch);
    plot(fRef/1e3, toDb(psdRef(:, ch)), '-', 'LineWidth', 1.2); hold on;
    plot(fRef/1e3, toDb(psdJetson(:, ch)), '--');
    grid on; xlabel('주파수 (kHz)'); ylabel('PSD (dB/Hz)');
    legend('MATLAB 정답', 'Jetson 결과');
    title(sprintf('채널 %d: 최대 오차 %.2e 전력/Hz, 피크 %.0f Hz', ch-1, maxErr(ch), peakHz(end, ch)));
end
print(fig1, fullfile(outDir, 'psd_compare.png'), '-dpng', '-r120');

fig2 = figure('Name', 'PSD 오차', 'Color', 'w');
plot(fRef/1e3, err(:, 1), '.', fRef/1e3, err(:, 2), '.');
grid on; xlabel('주파수 (kHz)'); ylabel('Jetson - MATLAB (전력/Hz)');
legend('채널 0', '채널 1'); title('오차는 float 연산 순서 차이 수준(1e-8 미만)이어야 한다');
print(fig2, fullfile(outDir, 'psd_error.png'), '-dpng', '-r120');

% ---- 3. 시간 지표: 표본 수·중앙값·p95 (Toolbox 없이 백분위 계산) ----------------------
pct = @(v, p) interp1(linspace(0, 100, numel(v)), sort(v(:)), p);   % 선형 보간 백분위
tStat = [median(proc), pct(proc, 95), min(proc), max(proc);
         median(rtt),  pct(rtt, 95),  min(rtt),  max(rtt)];

fig3 = figure('Name', '처리·왕복 시간', 'Color', 'w');
subplot(1, 2, 1);
plot(1:nRun, proc, 'o-', 1:nRun, rtt, 's-'); grid on;
xlabel('실행 번호'); ylabel('ms'); legend('처리 시간 (processing)', '왕복 시간 (roundtrip)');
title(sprintf('%d회 실행 (첫 실행은 warm-up)', nRun));
subplot(1, 2, 2);
plot(sort(proc), (1:nRun)/nRun, 'o-', sort(rtt), (1:nRun)/nRun, 's-'); grid on;
xlabel('ms'); ylabel('누적 비율'); title('경험적 분포 (p95 = 0.95 높이)');
print(fig3, fullfile(outDir, 'timing.png'), '-dpng', '-r120');

% ---- 4. 요약 표: 화면 출력과 summary.csv (학습 기록에 붙여 넣기) --------------------
summary = struct('runs', nRun, 'fs_hz', fs, 'n', N, ...
    'proc_median_ms', tStat(1,1), 'proc_p95_ms', tStat(1,2), ...
    'rtt_median_ms', tStat(2,1), 'rtt_p95_ms', tStat(2,2), ...
    'psd_max_err_ch0', maxErr(1), 'psd_max_err_ch1', maxErr(2), ...
    'peak_hz_ch0', peakHz(end,1), 'peak_hz_ch1', peakHz(end,2), ...
    'mean_power_ch0', meanPow(end,1), 'mean_power_ch1', meanPow(end,2));
names = fieldnames(summary);
fid = fopen(fullfile(outDir, 'summary.csv'), 'w');
fprintf(fid, '%s,', names{1:end-1}); fprintf(fid, '%s\n', names{end});
for k = 1:numel(names)
    fprintf(fid, '%.10g', summary.(names{k}));
    if k < numel(names), fprintf(fid, ','); else, fprintf(fid, '\n'); end
end
fclose(fid);
fprintf('실행 %d회, N=%d, Fs=%d Hz\n', nRun, N, fs);
fprintf('처리 시간  median %.3f ms  p95 %.3f ms  (min %.3f, max %.3f)\n', tStat(1,:));
fprintf('왕복 시간  median %.3f ms  p95 %.3f ms  (min %.3f, max %.3f)\n', tStat(2,:));
fprintf('PSD 최대 오차  채널0 %.3e  채널1 %.3e  (기준 1e-8)\n', maxErr);
fprintf('피크 주파수  채널0 %.0f Hz  채널1 %.0f Hz,  평균 전력 %.6f / %.6f\n', peakHz(end,:), meanPow(end,:));
fprintf('그림과 summary.csv: %s\n', outDir);
end
