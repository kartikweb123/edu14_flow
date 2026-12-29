module edu14_counter (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       en,
    input  wire       load,
    input  wire       up,
    input  wire [7:0] load_value,
    output reg  [7:0] count,
    output wire       terminal_count
);
    always @(posedge clk) begin
        if (!rst_n) begin
            count <= 8'h00;
        end else if (load) begin
            count <= load_value;
        end else if (en) begin
            if (up)
                count <= count + 8'd1;
            else
                count <= count - 8'd1;
        end
    end

    assign terminal_count = &count;
endmodule
