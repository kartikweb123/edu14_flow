module edu14_crc8 (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clear,
    input  wire        start,
    input  wire        valid,
    input  wire        last,
    input  wire [7:0]  data,
    output reg  [7:0]  crc,
    output reg  [15:0] byte_count,
    output reg         busy,
    output reg         done
);
    function [7:0] crc8_step;
        input [7:0] crc_in;
        input [7:0] data_in;
        reg   [7:0] value;
        integer     bit_index;
        begin
            value = crc_in ^ data_in;
            for (bit_index = 0; bit_index < 8; bit_index = bit_index + 1) begin
                if (value[7])
                    value = {value[6:0], 1'b0} ^ 8'h07;
                else
                    value = {value[6:0], 1'b0};
            end
            crc8_step = value;
        end
    endfunction

    always @(posedge clk) begin
        if (!rst_n) begin
            crc        <= 8'h00;
            byte_count <= 16'h0000;
            busy       <= 1'b0;
            done       <= 1'b0;
        end else if (clear) begin
            crc        <= 8'h00;
            byte_count <= 16'h0000;
            busy       <= 1'b0;
            done       <= 1'b0;
        end else if (start) begin
            crc        <= 8'h00;
            byte_count <= 16'h0000;
            busy       <= 1'b1;
            done       <= 1'b0;
        end else if (valid && busy) begin
            crc        <= crc8_step(crc, data);
            byte_count <= byte_count + 16'd1;
            if (last) begin
                busy <= 1'b0;
                done <= 1'b1;
            end
        end
    end
endmodule
