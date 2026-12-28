module edu14_smoke (
    input  wire       clk,
    input  wire       en,
    input  wire [7:0] a,
    input  wire [7:0] b,
    output reg  [7:0] q_plain,
    output reg  [7:0] q_en
);
    always @(posedge clk) begin
        q_plain <= a ^ b;
        if (en)
            q_en <= a + b;
    end
endmodule
