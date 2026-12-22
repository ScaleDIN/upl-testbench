// isa_bridge on the Olimex iCE40HX8K-EVB: tri-state pins and reset. Pins: hx8k-evb.pcf.
// Every slot signal goes through 5 V level shifters; the FPGA must never touch the slot directly.
`default_nettype none
module top (
    input  wire clk100,
    input  wire spi_sck, spi_cs_n, spi_mosi, output wire spi_miso, attn,
    inout  wire [15:0] sd, output wire [23:0] sa,
    output wire sbhe_n, bale, aen, ior_n, iow_n, memr_n, memw_n, sd_dir, dack6_n, tc, resetdrv, bclk,
    output reg  buf_oe_n,               // level shifters on; needs a pull-up, so they are off while the FPGA loads
    input  wire iochrdy, iocs16_n, memcs16_n, drq6, input wire [10:0] irq,
    output wire [17:0] ram_a, inout wire [15:0] ram_dq, output wire ram_cs_n, ram_oe_n, ram_we_n,
    output wire [1:0] led
);
    reg [15:0] n = 0; reg rst = 1;      // 0.33 ms after loading
    initial buf_oe_n = 1;
    always @(posedge clk100) begin if (!n[15]) n <= n + 1; rst <= !n[15]; buf_oe_n <= rst; end
    wire [15:0] d_out, d_in, ram_d, ram_q; wire d_oe, ram_drive;
    assign sd = d_oe ? d_out : 16'hzzzz;         assign d_in  = sd;
    assign ram_dq = ram_drive ? ram_d : 16'hzzzz; assign ram_q = ram_dq;
    assign ram_cs_n = 0; assign led = {attn, resetdrv};
    isa_bridge u (.clk(clk100), .rst(rst), .sck(spi_sck), .cs_n(spi_cs_n), .mosi(spi_mosi), .miso(spi_miso), .attn(attn),
        .a(sa), .sbhe_n(sbhe_n), .bale(bale), .aen(aen), .ior_n(ior_n), .iow_n(iow_n), .memr_n(memr_n), .memw_n(memw_n),
        .d_out(d_out), .d_oe(d_oe), .d_dir(sd_dir), .d_in(d_in), .iochrdy(iochrdy), .iocs16_n(iocs16_n), .memcs16_n(memcs16_n),
        .irq(irq), .drq6(drq6), .dack6_n(dack6_n), .tc(tc), .resetdrv(resetdrv), .bclk(bclk),
        .ram_a(ram_a), .ram_d(ram_d), .ram_q(ram_q), .ram_oe_n(ram_oe_n), .ram_we_n(ram_we_n), .ram_drive(ram_drive));
endmodule
`default_nettype wire
