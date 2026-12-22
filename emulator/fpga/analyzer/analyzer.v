// Logic analyzer for the UPL's ISA bus: iCE40HX1K-EVB + iCE40-DIO, 28 lines at 100 MHz. It only listens.
// Two ways to record (records and commands: README.md here):
//   cycles   one 64-bit record per bus strobe, and one per change of a watched line. Runs for as long as the Pi keeps up.
//   changes  every change of every watched line, 32 or 48 bits each, until the 512 KB SRAM is full.
`default_nettype none
module analyzer (
    input  wire        clk,             // 100 MHz
    input  wire [27:0] s0,              // the lines, already caught by a flip-flop in each pin
    input  wire        sck, cs_n, mosi, // SPI mode 0
    output reg         miso,
    output reg  [17:0] ram_a,           // SRAM 256K x 16, 10 ns
    output reg  [15:0] ram_d,
    input  wire [15:0] ram_q,
    output reg         ram_oe_n, ram_we_n, ram_drive
);
    localparam VERSION = 4'd1;
    localparam S0 = 0, S1 = 16, S2 = 8, S3 = 21;            // lines that can be strobes, signals.py
    initial begin ram_oe_n = 1; ram_we_n = 1; ram_drive = 0; miso = 0; end

    // ---- settings, shifted in by command 01
    reg [47:0] cfg = 0;                                    // first byte sent ends up at the bottom
    wire        c_run = cfg[0], c_compact = cfg[1], c_now = cfg[2];
    wire [27:0] c_watch = cfg[35:8];
    wire [3:0]  c_strobe = cfg[39:36];
    wire [4:0]  c_line = cfg[44:40]; wire c_high = cfg[45];         // trigger: this line goes to this level
    reg run = 0, clear = 1;                                 // clear: hold everything empty while settings arrive

    // ---- the lines. s1 is safe to use; s3 is 20 ns later, and s7 60 ns (kept in block RAM)
    reg [27:0] s1 = 0, s2 = 0, s3 = 0, s7 = 0, x = 0; reg any = 0;
    always @(posedge clk) begin
        s1 <= s0; s2 <= s1; s3 <= s2;
        x <= (s1 ^ s2) & c_watch; any <= |x;                // any belongs to s3
    end
    (* no_rw_check *) reg [27:0] delay [0:255]; reg [7:0] dw = 0, dr = 8'hFD;
    always @(posedge clk) begin dw <= dw + 1; dr <= dr + 1; delay[dw] <= s3; s7 <= delay[dr]; end
    // a strobe has moved when two samples in a row say so. When `ended` says it, s7 is the
    // second sample before the first one that moved: 10 to 20 ns before the edge.
    wire [3:0] f2 = {s2[S3], s2[S2], s2[S1], s2[S0]}, f3 = {s3[S3], s3[S2], s3[S1], s3[S0]};
    reg [3:0] f = 4'hF; reg act = 0, act_p = 0; reg [10:0] width = 0;
    integer i;
    always @(posedge clk) begin
        for (i = 0; i < 4; i = i + 1) if (f2[i] == f3[i]) f[i] <= f3[i] | ~c_strobe[i];
        act <= f != 4'hF; act_p <= act;
        if (!act) width <= 0; else if (width != 11'h7FF) width <= width + 1;
    end
    wire ended = act_p & !act;
    reg [3:0] fh = 4'hF; always @(posedge clk) if (f != 4'hF) fh <= f;
    reg [27:0] at_end;                                      // s7, but the strobes as the filter saw them: a short spike must not turn a write into a read
    always @* begin
        at_end = s7;
        if (c_strobe[0]) at_end[S0] = fh[0]; if (c_strobe[1]) at_end[S1] = fh[1];
        if (c_strobe[2]) at_end[S2] = fh[2]; if (c_strobe[3]) at_end[S3] = fh[3];
    end

    // ---- trigger: a line reaches the wanted level (after not having had it), or "now"
    wire [31:0] s2x = {4'h0, s2};
    reg hit = 0, was = 0, go = 0, first = 0;
    always @(posedge clk) begin
        hit <= s2x[c_line] == c_high; was <= run & (was | !hit);
        if (!run) begin go <= 0; first <= 0; end
        else if (!go && (c_now || (was && hit))) begin go <= 1; first <= 1; end
        else if (emit) first <= 0;
    end

    // ---- records into a FIFO
    reg [23:0] t = 1; reg t_max = 0, pend = 0, gap = 0, full = 0, over = 0; reg [7:0] lost = 0;
    reg [63:0] rec; reg rec_v = 0;
    wire cyc = ended & !c_compact;
    wire emit = go & !(c_compact & over) & (cyc | any | pend | first | t_max);
    always @(posedge clk) begin
        rec_v <= emit & !full;
        rec <= c_compact ? {16'h0, t[15:0], (t[15:4] != 0 || t[23:16] != 0 || t[3:0] == 15) ? 4'hF : t[3:0], s3}
                         : {gap, cyc ? width : 11'd0, t, cyc ? at_end : s3};
        if (go && cyc && (any | first)) pend <= 1; else if (emit) pend <= 0;     // both at once: the change goes one clock later
        t_max <= c_compact ? t >= 24'd65533 : t >= 24'hFFFFFC;
        if (!go) t <= 1; else if (emit && !full) begin t <= 1; t_max <= 0; end else if (t != 24'hFFFFFF) t <= t + 1;
        if (emit) begin
            gap <= full;
            if (full) begin over <= 1; if (lost != 8'hFF) lost <= lost + 1; end
        end
        if (clear) begin lost <= 0; gap <= 0; over <= 0; pend <= 0; end
    end

    (* no_rw_check *) reg [63:0] fifo [0:511]; reg [8:0] fw = 0, fr = 0, fw_d = 0, used = 0; reg [63:0] fq;
    always @(posedge clk) begin
        if (rec_v) begin fifo[fw] <= rec; fw <= fw + 1; end
        fq <= fifo[fr]; fw_d <= fw; used <= fw - fr; full <= used >= 9'd500;
        if (clear) begin fw <= 0; fw_d <= 0; end
    end

    // ---- SRAM as a second, big FIFO of 16-bit words. A write takes 2 clocks, WE is low for the middle 10 ns.
    reg [17:0] wp = 0, rp = 0, level = 0, ra = 0; reg room = 1, ph = 0, wr = 0; reg [1:0] sel = 0, rd = 0;
    reg want = 0; reg [15:0] word = 0;                      // want: the SPI side needs the word at ra
    wire have = fw_d != fr;
    wire last = c_compact ? sel == (fq[31:28] == 4'hF ? 2'd2 : 2'd1) : sel == 2'd3;
    reg fetch;                                              // from the SPI side
    always @(posedge clk) begin
        level <= wp - rp; room <= level < 18'h3FFF0; ph <= 0; wr <= 0;
        if (rd != 0) begin
            rd <= rd - 1;
            if (rd == 3) ram_oe_n <= 0;                     // one clock after our own data has gone
            if (rd == 1) begin word <= ram_q; ram_oe_n <= 1; end
        end else if (ph) wp <= wp + 1;
        else if (want) begin ram_a <= ra; ra <= ra + 1; ram_drive <= 0; rd <= 3; want <= 0; end
        else if (have && room) begin
            ram_a <= wp; ram_d <= fq[sel * 16 +: 16]; ram_drive <= 1; ph <= 1; wr <= 1;
            sel <= last ? 2'd0 : sel + 1; if (last) fr <= fr + 1;
        end else ram_drive <= 0;
        if (fetch) want <= 1;
        if (start_read) ra <= rp;
        if (clear) begin wp <= 0; fr <= 0; sel <= 0; ph <= 0; end
    end
    always @(negedge clk) ram_we_n <= !wr;

    // ---- SPI in. Every frame starts with a command byte. It is carried out when CS goes up and all its bytes XOR to A5.
    // The flash chip sees the same frames, so no command may look like the one that wakes it, AB.
    //   01 check, 6 bytes of cfg     clear everything, then run if cfg[0]
    //   02 check                     stop; what is recorded stays
    //   05                           read (below). No check byte, because it changes nothing
    //   06 check, words (2 bytes)    these words have arrived: free them
    reg [2:0] sck_s = 0; reg [7:0] cs_s = 8'hFF; reg [1:0] mosi_s = 0;
    always @(posedge clk) begin sck_s <= {sck_s[1:0], sck}; cs_s <= {cs_s[6:0], cs_n}; mosi_s <= {mosi_s[0], mosi}; end
    wire up = sck_s[1] & !sck_s[2] & !cs_s[1], done = cs_s[6] & !cs_s[7];
    reg [2:0] bitn = 0; reg [7:0] sh = 0, cmd = 0, chk = 0, seq = 0; reg byte_in = 0, head = 1; reg [15:0] arg = 0;
    reg start_read = 0;
    always @(posedge clk) begin
        byte_in <= up && bitn == 7; start_read <= 0;
        if (up) begin sh <= {sh[6:0], mosi_s[1]}; bitn <= bitn + 1; end
        if (byte_in) begin
            chk <= chk ^ sh; head <= 0;
            if (head) begin
                cmd <= sh; start_read <= sh == 8'h05;
                if (sh == 8'h01) begin clear <= 1; run <= 0; end
            end else begin
                arg <= {sh, arg[15:8]};
                if (cmd == 8'h01) cfg <= {sh, cfg[47:8]};
            end
        end
        if (c_compact && over) run <= 0;                    // changes: without a gap, or not at all
        if (done) begin
            if (chk == 8'hA5) begin
                if (cmd == 8'h01) begin run <= c_run; clear <= 0; end
                if (cmd == 8'h02) run <= 0;
                if (cmd == 8'h06) rp <= rp + {2'b0, arg};
                if (cmd == 8'h01 || cmd == 8'h02 || cmd == 8'h06) seq <= seq + 1;
            end
        end
        if (cs_s[1]) bitn <= 0;
        if (cs_s[7]) begin chk <= 0; cmd <= 0; head <= 1; end
        if (clear) rp <= 0;
    end

    // ---- SPI out, for command 05: 1 byte nothing, 7 bytes state, 1024 words, 1 byte nothing, CRC-16 of state and words
    reg [7:0] cur = 0, nxt = 0; reg [11:0] n = 0; reg [15:0] crc = 0; reg [23:0] st = 0;
    wire in_state = n < 7, in_data = n >= 7 && n < 2055;    // n: which byte nxt will be
    reg sum = 0, nsum = 0;                                  // the byte on the wire counts for the CRC
    wire fb = crc[15] ^ cur[7];
    always @(posedge clk) begin
        fetch <= 0;
        if (start_read) begin n <= 0; crc <= 16'hFFFF; st <= {6'h0, level}; end
        nsum <= in_state | in_data;
        nxt <= cmd != 8'h05 ? 8'h00 :
               n == 0 ? 8'hA5 : n == 1 ? {VERSION, over, c_compact, go, run} : n == 2 ? lost : n == 3 ? seq :
               n == 4 ? st[7:0] : n == 5 ? st[15:8] : n == 6 ? st[23:16] :
               in_data ? (n[0] ? word[7:0] : word[15:8]) :
               n == 2056 ? crc[15:8] : n == 2057 ? crc[7:0] : 8'h00;
        if (up) begin
            if (sum) crc <= {crc[14:0], 1'b0} ^ (fb ? 16'h1021 : 16'h0);
            if (bitn == 7) begin
                cur <= nxt; miso <= nxt[7]; sum <= nsum && cmd == 8'h05;
                if (cmd == 8'h05) begin
                    n <= n + 1;
                    if (n == 5 || (in_data && !n[0])) fetch <= 1;           // the next word, while there is time
                end
            end else begin cur <= {cur[6:0], 1'b0}; miso <= cur[6]; end
        end
        if (cs_s[1]) begin cur <= 0; miso <= 0; sum <= 0; end
    end
endmodule

module top (
    input  wire clk100,
    input  wire [27:0] in,
    input  wire spi_sck, spi_cs_n, spi_mosi, output wire spi_miso,
    output wire [17:0] ram_a, inout wire [15:0] ram_dq, output wire ram_cs_n, ram_oe_n, ram_we_n
);
    wire so, drive; wire [15:0] d; wire [27:0] s0;
    SB_IO #(.PIN_TYPE(6'b000000)) pins [27:0] (.PACKAGE_PIN(in), .INPUT_CLK(clk100), .D_IN_0(s0));
    assign spi_miso = spi_cs_n ? 1'bz : so;                 // this wire also belongs to the flash chip
    assign ram_dq = drive ? d : 16'hzzzz; assign ram_cs_n = 0;
    analyzer u (.clk(clk100), .s0(s0), .sck(spi_sck), .cs_n(spi_cs_n), .mosi(spi_mosi), .miso(so),
        .ram_a(ram_a), .ram_d(d), .ram_q(ram_dq), .ram_oe_n(ram_oe_n), .ram_we_n(ram_we_n), .ram_drive(drive));
endmodule

module analyzer_sim (                                       // what sim.cpp builds: the pins' flip-flops written out
    input wire clk, input wire [27:0] in, input wire sck, cs_n, mosi, output wire miso,
    output wire [17:0] ram_a, output wire [15:0] ram_d, input wire [15:0] ram_q, output wire ram_oe_n, ram_we_n, ram_drive);
    reg [27:0] s0 = 0; always @(posedge clk) s0 <= in;
    analyzer u (.clk(clk), .s0(s0), .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(miso),
        .ram_a(ram_a), .ram_d(ram_d), .ram_q(ram_q), .ram_oe_n(ram_oe_n), .ram_we_n(ram_we_n), .ram_drive(ram_drive));
endmodule
`default_nettype wire
