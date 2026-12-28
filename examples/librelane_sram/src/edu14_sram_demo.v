module edu14_sram_demo (
    input  wire       clk,
    input  wire       ce,
    input  wire       we,
    input  wire [7:0] addr,
    input  wire [7:0] wdata,
    input  wire [7:0] xor_mask,
    output wire [7:0] rdata
);
    wire [7:0] sram_q;
    reg [7:0] mask_q;

    SRAM_256X8 u_sram (
        .CLK(clk),
        .CE(ce),
        .WE(we),
        .A(addr),
        .D(wdata),
        .Q(sram_q)
    );

    always @(posedge clk)
        mask_q <= xor_mask;

    assign rdata = sram_q ^ mask_q;
endmodule
