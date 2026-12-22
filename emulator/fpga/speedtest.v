// Speed test for a Pi and a bare Olimex board: isa_bridge with a pretend card inside the FPGA. See SPEEDTEST.md.
// Card registers, 16 bits: 3392h counts its own reads; writing n to 1390h asks for n words by DMA (word k = k * 40503);
// bit 0 of 2392h is the IRQ10 line; the rest of 390h + 800h*n (+2) is memory.
`default_nettype none
module speedtest_core (input wire clk, rst, sck, cs_n, mosi, output wire miso, attn,
    output wire [17:0] ram_a, output wire [15:0] ram_d, input wire [15:0] ram_q, output wire ram_oe_n, ram_we_n, ram_drive);
    wire [23:0] a; wire [15:0] d_out; wire aen, ior_n, iow_n, dack6_n;
    reg [15:0] mem [0:15]; reg [15:0] cnt, left, k, q; reg irq, ior_p, iow_p;
    reg card, drq; reg [3:0] n;                                     // the address is steady long before the strobe
    always @(posedge clk) begin
        card <= !aen && a[10:4] == 7'h39 && a[23:16] == 0; n <= {a[13:11], a[1]}; drq <= left != 0;
        ior_p <= ior_n; iow_p <= iow_n;
        q <= !dack6_n ? k : !card ? 16'hFFFF : n == 13 ? cnt : mem[n];
        if (ior_n && !ior_p) begin                                  // a read has ended
            if (!dack6_n) begin k <= k + 16'd40503; left <= left - 1; end
            else if (card && n == 13) cnt <= cnt + 1;
        end
        if (iow_n && !iow_p && card) begin                          // a write has ended
            mem[n] <= d_out;
            if (n == 13) cnt <= d_out;
            if (n == 4) begin left <= d_out; k <= 0; end
            if (n == 9) irq <= d_out[0];
        end
        if (rst) begin cnt <= 0; left <= 0; k <= 0; irq <= 0; ior_p <= 1; iow_p <= 1; end
    end
    isa_bridge u (.clk(clk), .rst(rst), .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(miso), .attn(attn), .a(a), .aen(aen),
        .ior_n(ior_n), .iow_n(iow_n), .d_out(d_out), .d_in(q), .iochrdy(1'b1), .iocs16_n(!card), .memcs16_n(1'b1), .irq({4'b0, irq, 6'b0}),
        .drq6(drq), .dack6_n(dack6_n), .ram_a(ram_a), .ram_d(ram_d), .ram_q(ram_q), .ram_we_n(ram_we_n), .ram_oe_n(ram_oe_n), .ram_drive(ram_drive));
endmodule

module speedtest_sim (input wire clk, rst, sck, cs_n, mosi, output wire miso, attn);      // with a pretend SRAM
    wire [17:0] ra; wire [15:0] rd; wire oe, we, dr; reg [15:0] ram [0:8191]; reg [15:0] rq;
    always @(posedge clk) begin if (!we) ram[ra[12:0]] <= rd; rq <= ram[ra[12:0]]; end
    speedtest_core c (.clk(clk), .rst(rst), .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(miso), .attn(attn),
        .ram_a(ra), .ram_d(rd), .ram_q(rq), .ram_oe_n(oe), .ram_we_n(we), .ram_drive(dr));
endmodule

module speedtest (input wire clk100, sck, cs_n, mosi, output wire miso, attn, output wire [1:0] led,
    output wire [17:0] ram_a, inout wire [15:0] ram_dq, output wire ram_cs_n, ram_oe_n, ram_we_n);
    reg [15:0] n = 0; reg rst = 1; always @(posedge clk100) begin if (!n[15]) n <= n + 1; rst <= !n[15]; end
    wire [15:0] rd; wire dr; assign ram_dq = dr ? rd : 16'hzzzz; assign ram_cs_n = 0;
    wire so; assign miso = cs_n ? 1'bz : so;                        // this wire also belongs to the flash chip
    speedtest_core c (.clk(clk100), .rst(rst), .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(so), .attn(attn),
        .ram_a(ram_a), .ram_d(rd), .ram_q(ram_dq), .ram_oe_n(ram_oe_n), .ram_we_n(ram_we_n), .ram_drive(dr));
    assign led = {attn, !rst};
endmodule
`default_nettype wire
