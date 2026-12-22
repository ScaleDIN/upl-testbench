// Raspberry Pi (SPI) to ISA bus bridge for the UPL: the CPU's side of the ISA slot.
// Runs I/O and memory cycles, follows the interrupt lines, and does DMA channel 6 into its own SRAM.
// One 100 MHz clock. Commands and answers: README.md here. Chip pins and tri-states: top.v.
`default_nettype none

module isa_bridge (
    input  wire        clk,
    input  wire        rst,
    // SPI mode 0, 8 bits, most significant bit first
    input  wire        sck, cs_n, mosi,
    output reg         miso,
    output reg         attn,            // to the Pi: an interrupt is waiting, or the DMA is finished
    // ISA
    output reg  [23:0] a,               // SA0-SA19, LA17-LA23
    output reg         sbhe_n, bale, aen,
    output reg         ior_n, iow_n, memr_n, memw_n,
    output reg  [15:0] d_out,
    output reg         d_oe,            // the FPGA drives its data pins
    output reg         d_dir,           // level shifters: 1 = towards the slot
    input  wire [15:0] d_in,
    input  wire        iochrdy, iocs16_n, memcs16_n,
    input  wire [10:0] irq,             // 3 4 5 6 7 9 10 11 12 14 15
    input  wire        drq6,
    output reg         dack6_n, tc, resetdrv,
    output reg         bclk,            // 8.33 MHz
    // SRAM 256K x 16
    output reg  [17:0] ram_a,
    output reg  [15:0] ram_d,
    input  wire [15:0] ram_q,
    output reg         ram_oe_n, ram_we_n, ram_drive
);
    localparam NOP = 0, OUT16 = 1, OUT8 = 2, IN16 = 3, IN8 = 4, WR8 = 5, WR16 = 6, RD8 = 7, RD16 = 8,
               STATUS = 9, CLEAR = 10, ARM = 11, STOP = 12, FETCH = 13, RESET = 14, LEFT = 15;

    // ---- inputs from another clock, through two flip-flops
    reg [2:0] sck_s, cs_s; reg [1:0] mosi_s, rdy_s, iocs_s, memcs_s, drq_s;
    reg [10:0] irq_a, irq_s, irq_p;
    always @(posedge clk) begin
        sck_s <= {sck_s[1:0], sck}; cs_s <= {cs_s[1:0], cs_n}; mosi_s <= {mosi_s[0], mosi};
        rdy_s <= {rdy_s[0], iochrdy}; iocs_s <= {iocs_s[0], iocs16_n}; memcs_s <= {memcs_s[0], memcs16_n};
        drq_s <= {drq_s[0], drq6}; irq_a <= irq; irq_s <= irq_a; irq_p <= irq_s;
    end
    wire sck_up = sck_s[1] & ~sck_s[2];
    wire sel    = ~cs_s[1];

    // ---- command queue: {op, address, data}
    reg [43:0] cq [0:255]; reg [7:0] cq_w, cq_r; reg [43:0] cq_q; reg cq_we; reg [43:0] cq_d;
    reg [7:0] cq_used; reg cq_full;     // late by two clocks, which the limits allow for
    always @(posedge clk) begin cq_used <= cq_w - cq_r; cq_full <= cq_used >= 8'd248; end
    always @(posedge clk) begin if (cq_we) cq[cq_w] <= cq_d; cq_q <= cq[cq_r]; end

    // ---- answer queue, bytes
    reg [7:0] aq [0:511]; reg [8:0] aq_w, aq_r; reg [7:0] aq_q; reg aq_we; reg [7:0] aq_d;
    reg [8:0] aq_used; reg aq_room;
    always @(posedge clk) begin aq_used <= aq_w - aq_r; aq_room <= aq_used < 9'd496; end
    reg aq_has;                         // one clock late, so that aq_q has caught up with a new byte
    always @(posedge clk) aq_has <= aq_w != aq_r;
    always @(posedge clk) begin if (aq_we) aq[aq_w] <= aq_d; aq_q <= aq[aq_r]; end

    // ---- SPI receive: how many bytes follow each command byte
    function [2:0] extra(input [3:0] op);
        case (op)
            OUT16: extra = 4; OUT8: extra = 3; IN16, IN8: extra = 2; WR8: extra = 4; WR16: extra = 5;
            RD8, RD16: extra = 3; CLEAR: extra = 2; ARM: extra = 5; FETCH: extra = 2; RESET: extra = 1;
            default: extra = 0;
        endcase
    endfunction
    reg [2:0] bitn; reg [7:0] sh; reg [3:0] op; reg [2:0] left, cnt; reg [39:0] arg; reg have; reg lost, clr_lost;
    wire [7:0] rx = {sh[6:0], mosi_s[1]};
    reg byte_in; reg [7:0] byte_v;
    always @(posedge clk) begin
        cq_we <= 0; byte_in <= 0;
        if (cq_we) cq_w <= cq_w + 1;
        if (clr_lost) lost <= 0;
        if (!sel) begin bitn <= 0; left <= 0; end
        else if (sck_up) begin
            sh <= rx; bitn <= bitn + 1;
            if (bitn == 7) begin byte_in <= 1; byte_v <= rx; end
        end
        if (byte_in) begin
            if (left == 0) begin
                op <= byte_v[3:0]; left <= extra(byte_v[3:0]); cnt <= 0; arg <= 0;
                if (byte_v[3:0] != NOP && extra(byte_v[3:0]) == 0) have <= 1;
            end else begin
                arg[cnt * 8 +: 8] <= byte_v; cnt <= cnt + 1; left <= left - 1;
                if (left == 1) have <= 1;
            end
        end
        if (have) begin
            have <= 0;
            if (cq_full) lost <= 1;          // never silently: STATUS reports it
            else begin
                cq_we <= 1;
                case (op)
                    OUT16, OUT8, IN16, IN8: cq_d <= {op, 8'h00, arg[15:0], arg[31:16]};
                    CLEAR, FETCH, RESET:    cq_d <= {op, 24'h0, arg[15:0]};
                    default:                cq_d <= {op, arg[23:0], arg[39:24]};
                endcase
            end
        end
        if (rst) begin cq_w <= 0; have <= 0; lost <= 0; cq_we <= 0; left <= 0; bitn <= 0; end
    end

    // ---- SPI send. An answer byte leaves the queue only when the Pi has clocked all of it, so nothing is
    // lost if the Pi ends the transfer early. 00 = nothing to say yet.
    reg [7:0] cur, nxt; reg cur_v, nxt_v; reg [2:0] obit; reg [1:0] aq_wait;
    always @(posedge clk) begin
        if (aq_wait != 0) aq_wait <= aq_wait - 1;
        if (!nxt_v && aq_wait == 0 && aq_has) begin
            nxt <= aq_q; nxt_v <= 1; aq_r <= aq_r + 1; aq_wait <= 2;
        end
        if (!sel) begin
            obit <= 7;
            miso <= cur_v & cur[7];
            if (!cur_v && nxt_v) begin cur <= nxt; cur_v <= 1; nxt_v <= 0; miso <= nxt[7]; end
        end else if (sck_up) begin
            obit <= obit - 1;
            if (obit == 0) begin
                cur <= nxt; cur_v <= nxt_v; miso <= nxt_v & nxt[7];
                if (nxt_v) nxt_v <= 0;
            end else miso <= cur_v & cur[obit - 1];
        end
        if (rst) begin aq_r <= 0; aq_wait <= 0; cur_v <= 0; nxt_v <= 0; miso <= 0; end
    end

    // ---- interrupts, like an edge-triggered 8259: a request needs a rising edge and is dropped
    // again if the line goes low before it is taken. SERPA's one INT pin drives both IRQ10 and
    // DRQ6, so a plain edge latch would report interrupts that were only DMA requests.
    reg [10:0] pend; reg [10:0] clr; reg dma_done;
    always @(posedge clk) begin
        pend <= ((pend & ~clr) | (irq_s & ~irq_p)) & irq_s;
        attn <= (pend != 0) | dma_done;
        if (rst) pend <= 0;
    end

    // ---- bus clock; everything on the bus moves on its half periods (60 ns)
    reg [2:0] div; reg tick;
    always @(posedge clk) begin
        tick <= (div == 4); div <= (div == 5) ? 0 : div + 1;
        if (div == 5) bclk <= ~bclk;
        if (rst) begin div <= 0; bclk <= 0; tick <= 0; end
    end

    // ---- the engine
    localparam S_IDLE = 0, S_GET = 1, S_DO = 2, S_ADDR = 3, S_CMD = 4, S_HOLD = 5, S_GAP = 6, S_SEND = 7,
               S_FETCH = 8, S_FETCH2 = 9, S_D_ACK = 10, S_D_CMD = 11, S_D_HOLD = 12, S_D_NEXT = 13, S_D_END = 14, S_STORE = 15, S_GET2 = 16;
    reg [4:0] st; reg [43:0] cmd; reg [4:0] h; reg [10:0] slow;
    reg [3:0] c_op; reg [15:0] c_d;
    reg wide, wr, mem, second, cs16, timeout, hang;
    reg [15:0] rd; reg [2:0] sn; reg [15:0] left_f; reg [1:0] rw;
    reg armed, last; reg [23:0] dma_a; reg [16:0] dma_n; reg [16:0] ram_w; reg [16:0] ram_r; reg [3:0] burst;
    // flip-flops wake up as 0, which would be every strobe at once: start them the safe way
    initial begin
        ior_n = 1; iow_n = 1; memr_n = 1; memw_n = 1; dack6_n = 1; sbhe_n = 1; resetdrv = 1;
        aen = 0; tc = 0; bale = 0; d_oe = 0; d_dir = 0; ram_we_n = 1; ram_oe_n = 1; ram_drive = 0;
    end
    reg [4:0] width;

    always @(posedge clk) begin
        aq_we <= 0; clr <= 0; clr_lost <= 0; cmd <= cq_q;
        if (aq_we) aq_w <= aq_w + 1;
        case (st)
        S_IDLE: begin
            ram_oe_n <= 1; ram_we_n <= 1; ram_drive <= 0;
            if (armed && drq_s[1]) begin if (tick && !bclk) begin st <= S_D_ACK; h <= 0; burst <= 0; aen <= 1; bale <= 1; sbhe_n <= 0; a <= dma_a; end end
            else if (cq_w != cq_r) st <= S_GET;
        end
        S_GET: st <= S_GET2;                            // queue memory answers one clock later,
        S_GET2: st <= S_DO;                             // and is slow, so it gets its own register
        S_DO: begin
            c_op <= cmd[43:40]; a <= (cmd[43:40] <= RD16) ? cmd[39:16] : a; c_d <= cmd[15:0];
            second <= 0; sn <= 0; cs16 <= 0; h <= 0;
            wide <= cmd[43:40] == OUT16 || cmd[43:40] == IN16 || cmd[43:40] == WR16 || cmd[43:40] == RD16;
            wr   <= cmd[43:40] == OUT16 || cmd[43:40] == OUT8 || cmd[43:40] == WR8  || cmd[43:40] == WR16;
            mem  <= cmd[43:40] >= WR8 && cmd[43:40] <= RD16;
            cq_r <= cq_r + 1; st <= S_IDLE;
            case (cmd[43:40])
                OUT16, OUT8, IN16, IN8, WR8, WR16, RD8, RD16: st <= S_ADDR;
                STATUS: begin rd <= {hang, lost, dma_done, armed, 1'b0, pend}; hang <= 0; clr_lost <= 1; st <= S_SEND; end
                LEFT:   begin rd <= dma_n[15:0]; st <= S_SEND; end
                CLEAR:  clr <= cmd[10:0];
                ARM:    begin dma_a <= {cmd[39:17], 1'b0}; dma_n <= {cmd[15:0] == 0, cmd[15:0]}; armed <= 1; dma_done <= 0; ram_w <= 0; ram_r <= 0; end
                STOP:   begin armed <= 0; dma_done <= 0; end
                FETCH:  begin left_f <= cmd[15:0]; sn <= 0; st <= S_FETCH; end
                RESET:  resetdrv <= cmd[0];
                default: ;
            endcase
        end

        // one ISA cycle. h counts half bus clocks.
        S_ADDR: if (tick && (h != 0 || !bclk)) begin
            h <= h + 1;
            if (h == 0) begin
                bale <= 1; sbhe_n <= ~(wide && !second || a[0]);
                d_dir <= wr;
                d_out <= second ? {c_d[15:8], c_d[15:8]} : wide ? c_d : {c_d[7:0], c_d[7:0]};
            end
            if (h == 1) begin bale <= 0; d_oe <= wr; end
            if (h == 3) begin
                ior_n <= ~(!mem && !wr); iow_n <= ~(!mem && wr); memr_n <= ~(mem && !wr); memw_n <= ~(mem && wr);
                cs16 <= mem ? ~memcs_s[1] : ~iocs_s[1];
                width <= (mem ? ~memcs_s[1] : ~iocs_s[1]) && !second ? 5'd5 : 5'd10;
                h <= 0; slow <= 0; timeout <= 0; st <= S_CMD;
            end
        end
        S_CMD: begin
            slow <= slow + 1; if (slow == 11'h7FF) timeout <= 1;          // 20 us: a card holds IOCHRDY for ever
            if (tick) begin
                if (h != 5'd31) h <= h + 1;
                if (h + 1 >= width && (rdy_s[1] || timeout)) begin
                    if (!rdy_s[1]) hang <= 1;
                    ior_n <= 1; iow_n <= 1; memr_n <= 1; memw_n <= 1;
                    if (second)      rd[15:8] <= d_in[7:0];
                    else if (wide)   rd <= d_in;
                    else             rd <= {8'h00, (a[0] && cs16) ? d_in[15:8] : d_in[7:0]};
                    h <= 0; st <= S_HOLD;
                end
            end
        end
        S_HOLD: if (tick) begin                         // write data stays 60 ns after the strobe
            d_oe <= 0; h <= 0;
            if (wide && !cs16 && !second) begin second <= 1; end
            st <= S_GAP;
        end
        S_GAP: if (tick) begin
            d_dir <= 0; h <= h + 1;
            if (h == 1) begin
                h <= 0;
                if (second && !a[0]) begin a[0] <= 1; st <= S_ADDR; end      // 8-bit card: high byte at the odd address
                else begin sbhe_n <= 1; st <= wr ? S_IDLE : S_SEND; end
            end
        end
        S_SEND: if (aq_room) begin
            aq_we <= 1; sn <= sn + 1;
            aq_d <= sn == 0 ? 8'hA5 : sn == 1 ? rd[7:0] : rd[15:8];
            if (sn == 2) st <= S_IDLE;
        end

        // send what the DMA stored: A5, then left_f words
        S_FETCH: if (aq_room) begin
            if (sn == 0) begin aq_we <= 1; aq_d <= 8'hA5; sn <= 1; end
            else if (left_f == 0) st <= S_IDLE;
            else begin ram_a <= {1'b0, ram_r}; ram_oe_n <= 0; ram_drive <= 0; rw <= 0; st <= S_FETCH2; end
        end
        S_FETCH2: begin
            rw <= rw + 1;
            if (rw == 2) begin rd <= ram_q; aq_we <= 1; aq_d <= ram_q[7:0]; end
            if (rw == 3) begin aq_we <= 1; aq_d <= rd[15:8]; ram_r <= ram_r + 1; left_f <= left_f - 1; st <= S_FETCH; end
        end

        // DMA channel 6, demand mode, card to memory. The address goes out as on a PC: SERPA picks the
        // half of its 32-bit word with SA1, so it may look at it. MEMW stays off: the memory is ours.
        S_D_ACK: if (tick) begin
            h <= h + 1;
            if (h == 0) dack6_n <= 0;
            if (h == 2) begin ior_n <= 0; h <= 0; slow <= 0; timeout <= 0; tc <= (dma_n == 1); last <= (dma_n == 1); st <= S_D_CMD; end
        end
        S_D_CMD: begin
            slow <= slow + 1; if (slow == 11'h7FF) timeout <= 1;
            if (tick) begin
                if (h != 5'd31) h <= h + 1;
                if (h >= 5 && (rdy_s[1] || timeout)) begin
                    if (!rdy_s[1]) hang <= 1;
                    ior_n <= 1; ram_a <= {1'b0, ram_w}; ram_d <= d_in; ram_drive <= 1; ram_oe_n <= 1; rw <= 0;
                    ram_w <= ram_w + 1; dma_n <= dma_n - 1; dma_a <= dma_a + 2; h <= 0; st <= S_STORE;
                end
            end
        end
        S_STORE: begin
            rw <= rw + 1;
            if (rw == 0) ram_we_n <= 0;
            if (rw == 2) ram_we_n <= 1;
            if (rw == 3) begin ram_drive <= 0; st <= S_D_HOLD; end
        end
        S_D_HOLD: if (tick) begin tc <= 0; a <= last ? a : dma_a; burst <= burst + 1; h <= 0; st <= S_D_NEXT; end
        S_D_NEXT: if (tick) begin                       // time for the card to take DRQ away
            h <= h + 1;
            if (h == 2) begin
                h <= 0;
                if (last) begin armed <= 0; dma_done <= 1; dack6_n <= 1; st <= S_D_END; end
                else if (drq_s[1] && burst != 0) begin  // 16 words at a time, then other cycles get a turn
                    ior_n <= 0; slow <= 0; timeout <= 0; tc <= (dma_n == 1); last <= (dma_n == 1); st <= S_D_CMD;
                end else begin dack6_n <= 1; st <= S_D_END; end
            end
        end
        S_D_END: if (tick) begin
            h <= h + 1; aen <= 0; bale <= 0; sbhe_n <= 1;
            if (h == 1) st <= cq_w != cq_r ? S_GET : S_IDLE;
        end
        endcase

        if (rst) begin
            st <= S_IDLE; cq_r <= 0; aq_w <= 0; aq_we <= 0; a <= 0; sbhe_n <= 1; bale <= 0; aen <= 0; h <= 0;
            ior_n <= 1; iow_n <= 1; memr_n <= 1; memw_n <= 1; d_oe <= 0; d_dir <= 0; dack6_n <= 1; tc <= 0;
            resetdrv <= 1; armed <= 0; dma_done <= 0; hang <= 0; ram_we_n <= 1; ram_oe_n <= 1; ram_drive <= 0;
        end
    end
endmodule
`default_nettype wire
