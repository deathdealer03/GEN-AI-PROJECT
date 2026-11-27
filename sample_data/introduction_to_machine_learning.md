# Introduction to Machine Learning

## 1. Fundamentals of Supervised Learning
Supervised learning is the machine learning task of learning a function that maps an input to an output based on example input-output pairs. It infers a function from labeled training data consisting of a set of training examples.

In supervised learning, each example is a pair consisting of an input object (typically a vector) and a desired output value (also called the supervisory signal). A supervised learning algorithm analyzes the training data and produces an inferred function, which can be used for mapping new examples.

### Key Types:
1. **Classification**: When the output variable is a category, such as "red" or "blue", "disease" or "no disease".
2. **Regression**: When the output variable is a real or continuous value, such as "salary" or "price".

```mermaid
graph TD
    Data[Labeled Training Data] --> Model[Supervised Model Training]
    Model --> Evaluation[Loss Computation]
    Evaluation --> Optimization[Gradient Descent Update]
    Optimization --> Prediction[Inference & Predictions]
```

---

## 2. Loss Functions and Cost Functions
To train our machine learning model, we need a mathematical way to measure how well or poorly our model's predictions match the ground-truth targets. 

For regression tasks, the standard metric is **Mean Squared Error (MSE)**:
$$\text{MSE} = \frac{1}{N} \sum_{i=1}^N (y_i - \hat{y}_i)^2$$

For binary classification tasks, we typically use **Binary Cross-Entropy Loss (Log Loss)**:
$$\mathcal{L}(y, \hat{y}) = - [y \log(\hat{y}) + (1 - y) \log(1 - \hat{y})]$$

---

## 3. Optimization via Gradient Descent
Gradient descent is a first-order iterative optimization algorithm for finding a local minimum of a differentiable objective function. 

To find a local minimum of a function using gradient descent, we take steps proportional to the negative of the gradient (or approximate gradient) of the function at the current point.

### The Weight Update Rule:
$$w := w - \alpha \frac{\partial J(w)}{\partial w}$$

Where:
- $w$ is the parameter/weight being updated.
- $\alpha$ (alpha) is the **learning rate**, controlling the step size taken during each iteration.
- $\frac{\partial J(w)}{\partial w}$ is the derivative of the cost function with respect to parameter $w$.

If the learning rate $\alpha$ is too small, gradient descent can be slow to converge. If $\alpha$ is too large, gradient descent can overshoot the minimum and fail to converge or even diverge.
